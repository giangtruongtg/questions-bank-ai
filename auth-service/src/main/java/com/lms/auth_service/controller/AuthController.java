package com.lms.auth_service.controller;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.time.Duration;
import java.time.OffsetDateTime;
import java.util.Base64;
import java.util.HexFormat;
import java.util.Map;
import java.util.UUID;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseCookie;
import org.springframework.http.ResponseEntity;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.web.bind.annotation.CookieValue;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

import com.lms.auth_service.entity.RefreshTokenEntity;
import com.lms.auth_service.entity.UserEntity;
import com.lms.auth_service.repository.RefreshTokenRepository;
import com.lms.auth_service.repository.UserRepository;
import com.lms.auth_service.service.JwtService;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;

@RestController
public class AuthController {

    private static final String REFRESH_COOKIE = "refresh_token";
    private static final SecureRandom RANDOM = new SecureRandom();

    private final UserRepository users;
    private final RefreshTokenRepository refreshTokens;
    private final PasswordEncoder passwordEncoder;
    private final JwtService jwtService;
    private final long refreshDays;
    private final long refreshRememberDays;

    public AuthController(
            UserRepository users,
            RefreshTokenRepository refreshTokens,
            PasswordEncoder passwordEncoder,
            JwtService jwtService,
            @Value("${app.jwt.refresh-days}") long refreshDays,
            @Value("${app.jwt.refresh-remember-days}") long refreshRememberDays
    ) {
        this.users = users;
        this.refreshTokens = refreshTokens;
        this.passwordEncoder = passwordEncoder;
        this.jwtService = jwtService;
        this.refreshDays = refreshDays;
        this.refreshRememberDays = refreshRememberDays;
    }

    public record LoginRequest(@NotBlank String username, @NotBlank String password, boolean remember) {}

    @GetMapping("/api/auth/health")
    public Map<String, String> health() {
        return Map.of("status", "ok", "service", "auth-service");
    }

    @GetMapping("/.well-known/jwks.json")
    public Map<String, Object> jwks() {
        return jwtService.getPublicJwks();
    }

    @PostMapping("/api/auth/login")
    public ResponseEntity<?> login(
            @Valid @RequestBody LoginRequest req,
            HttpServletRequest http
    ) throws Exception {
        String key = req.username().trim();
        var userOpt = users.findByUsernameIgnoreCaseOrEmailIgnoreCase(key, key);
        if (userOpt.isEmpty()) {
            return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                    .body(Map.of("detail", "Tên đăng nhập hoặc mật khẩu không đúng"));
        }

        UserEntity user = userOpt.get();
        if (!user.active) {
            return ResponseEntity.status(HttpStatus.FORBIDDEN)
                    .body(Map.of("detail", "Tài khoản đã bị khóa"));
        }
        if (user.lockedUntil != null && user.lockedUntil.isAfter(OffsetDateTime.now())) {
            return ResponseEntity.status(HttpStatus.LOCKED)
                    .body(Map.of("detail", "Tài khoản tạm khóa do nhập sai nhiều lần"));
        }
        if (!passwordEncoder.matches(req.password(), user.passwordHash)) {
            user.failedLoginAttempts += 1;
            if (user.failedLoginAttempts >= 5) {
                user.lockedUntil = OffsetDateTime.now().plusMinutes(15);
            }
            users.save(user);
            return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                    .body(Map.of("detail", "Tên đăng nhập hoặc mật khẩu không đúng"));
        }

        user.failedLoginAttempts = 0;
        user.lockedUntil = null;
        user.lastLoginAt = OffsetDateTime.now();
        users.save(user);

        String rawRefresh = generateOpaqueToken();
        long ttlDays = req.remember() ? refreshRememberDays : refreshDays;
        RefreshTokenEntity rt = new RefreshTokenEntity();
        rt.id = UUID.randomUUID().toString();
        rt.userId = user.id;
        rt.tokenHash = sha256Hex(rawRefresh);
        rt.familyId = UUID.randomUUID().toString();
        rt.rememberMe = req.remember();
        rt.expiresAt = OffsetDateTime.now().plusDays(ttlDays);
        rt.ipAddress = http.getRemoteAddr();
        rt.userAgent = truncate(http.getHeader("User-Agent"), 255);
        refreshTokens.save(rt);

        return buildTokenResponse(user, rawRefresh, Duration.ofDays(ttlDays));
    }

    @PostMapping("/api/auth/refresh")
    public ResponseEntity<?> refresh(
            @CookieValue(name = REFRESH_COOKIE, required = false) String rawCookie,
            HttpServletRequest http
    ) throws Exception {
        if (rawCookie == null || rawCookie.isBlank()) {
            return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                    .body(Map.of("detail", "Thiếu refresh token"));
        }

        var rtOpt = refreshTokens.findByTokenHash(sha256Hex(rawCookie));
        if (rtOpt.isEmpty()) {
            return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                    .header(HttpHeaders.SET_COOKIE, clearRefreshCookie().toString())
                    .body(Map.of("detail", "Refresh token không hợp lệ"));
        }

        RefreshTokenEntity oldRt = rtOpt.get();
        OffsetDateTime now = OffsetDateTime.now();

        // Phát hiện reuse attack: token đã bị thu hồi mà vẫn gửi lại -> thu hồi cả family
        if (oldRt.revokedAt != null) {
            refreshTokens.revokeFamily(oldRt.familyId, now);
            return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                    .header(HttpHeaders.SET_COOKIE, clearRefreshCookie().toString())
                    .body(Map.of("detail", "Phát hiện tái sử dụng token, phiên đã bị thu hồi"));
        }

        if (oldRt.expiresAt.isBefore(now)) {
            return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                    .header(HttpHeaders.SET_COOKIE, clearRefreshCookie().toString())
                    .body(Map.of("detail", "Phiên đăng nhập đã hết hạn"));
        }

        var userOpt = users.findById(oldRt.userId);
        if (userOpt.isEmpty() || !userOpt.get().active) {
            refreshTokens.revokeFamily(oldRt.familyId, now);
            return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                    .header(HttpHeaders.SET_COOKIE, clearRefreshCookie().toString())
                    .body(Map.of("detail", "Tài khoản không khả dụng"));
        }

        // Xoay vòng (rotate): thu hồi token cũ, cấp token mới cùng family_id
        String newRawRefresh = generateOpaqueToken();
        long ttlDays = oldRt.rememberMe ? refreshRememberDays : refreshDays;
        RefreshTokenEntity newRt = new RefreshTokenEntity();
        newRt.id = UUID.randomUUID().toString();
        newRt.userId = oldRt.userId;
        newRt.tokenHash = sha256Hex(newRawRefresh);
        newRt.familyId = oldRt.familyId;
        newRt.rememberMe = oldRt.rememberMe;
        newRt.expiresAt = now.plusDays(ttlDays);
        newRt.ipAddress = http.getRemoteAddr();
        newRt.userAgent = truncate(http.getHeader("User-Agent"), 255);
        refreshTokens.save(newRt);

        oldRt.revokedAt = now;
        oldRt.replacedById = newRt.id;
        refreshTokens.save(oldRt);

        return buildTokenResponse(userOpt.get(), newRawRefresh, Duration.ofDays(ttlDays));
    }

    @PostMapping("/api/auth/logout")
    public ResponseEntity<Void> logout(
            @CookieValue(name = REFRESH_COOKIE, required = false) String rawCookie
    ) {
        if (rawCookie != null && !rawCookie.isBlank()) {
            refreshTokens.findByTokenHash(sha256Hex(rawCookie)).ifPresent(rt -> {
                if (rt.revokedAt == null) {
                    rt.revokedAt = OffsetDateTime.now();
                    refreshTokens.save(rt);
                }
            });
        }
        return ResponseEntity.noContent()
                .header(HttpHeaders.SET_COOKIE, clearRefreshCookie().toString())
                .build();
    }

    private ResponseEntity<?> buildTokenResponse(UserEntity user, String rawRefresh, Duration maxAge) throws Exception {
        String accessToken = jwtService.createAccessToken(user);
        ResponseCookie cookie = ResponseCookie.from(REFRESH_COOKIE, rawRefresh)
                .httpOnly(true)
                .secure(false) // Đổi thành true khi chạy HTTPS thật
                .sameSite("Lax")
                .path("/api/auth")
                .maxAge(maxAge)
                .build();

        return ResponseEntity.ok()
                .header(HttpHeaders.SET_COOKIE, cookie.toString())
                .body(Map.of(
                        "access_token", accessToken,
                        "token_type", "bearer",
                        "expires_in", jwtService.getAccessExpiresInSeconds(),
                        "user", Map.of(
                                "id", user.id,
                                "username", user.username,
                                "full_name", user.fullName,
                                "role", user.role,
                                "must_change_password", user.mustChangePassword
                        )
                ));
    }

    private ResponseCookie clearRefreshCookie() {
        return ResponseCookie.from(REFRESH_COOKIE, "")
                .httpOnly(true)
                .secure(false)
                .sameSite("Lax")
                .path("/api/auth")
                .maxAge(0)
                .build();
    }

    private static String generateOpaqueToken() {
        byte[] bytes = new byte[48];
        RANDOM.nextBytes(bytes);
        return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
    }

    private static String sha256Hex(String value) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            return HexFormat.of().formatHex(md.digest(value.getBytes(StandardCharsets.UTF_8)));
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    private static String truncate(String s, int max) {
        if (s == null) return null;
        return s.length() <= max ? s : s.substring(0, max);
    }
}