package com.lms.auth_service.controller;

import java.util.List;
import java.util.Map;
import java.util.UUID;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.lms.auth_service.entity.UserEntity;
import com.lms.auth_service.entity.UserSubjectEntity;
import com.lms.auth_service.repository.UserRepository;
import com.lms.auth_service.repository.UserSubjectRepository;
import com.lms.auth_service.service.JwtService;
import com.nimbusds.jwt.JWTClaimsSet;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;

@RestController
@RequestMapping("/api/admin")
public class AdminController {

    private final UserRepository users;
    private final UserSubjectRepository userSubjects;
    private final PasswordEncoder passwordEncoder;
    private final JwtService jwtService;

    public AdminController(
            UserRepository users,
            UserSubjectRepository userSubjects,
            PasswordEncoder passwordEncoder,
            JwtService jwtService
    ) {
        this.users = users;
        this.userSubjects = userSubjects;
        this.passwordEncoder = passwordEncoder;
        this.jwtService = jwtService;
    }

    public record CreateUserRequest(
            @NotBlank String username,
            String email,
            @NotBlank String full_name,
            @NotBlank String password,
            @NotBlank @Pattern(regexp = "ADMIN|HEAD|LECTURER") String role,
            List<String> subject_codes
    ) {}

    public record AssignSubjectsRequest(List<String> subject_codes) {}

    private JWTClaimsSet verifyAdmin(String authHeader) {
        if (authHeader == null || !authHeader.startsWith("Bearer ")) {
            return null;
        }
        String token = authHeader.substring(7).trim();
        JWTClaimsSet claims = jwtService.verifyAccessToken(token);
        if (claims == null) return null;
        return claims;
    }

    private ResponseEntity<?> guardAdmin(JWTClaimsSet claims) {
        if (claims == null) {
            return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                    .body(Map.of("detail", "Thiếu hoặc sai Access Token"));
        }
        try {
            if (!"ADMIN".equals(claims.getStringClaim("role"))) {
                return ResponseEntity.status(HttpStatus.FORBIDDEN)
                        .body(Map.of("detail", "Chỉ ADMIN được thực hiện thao tác này"));
            }
        } catch (Exception e) {
            return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                    .body(Map.of("detail", "Token không hợp lệ"));
        }
        return null;
    }

    private Map<String, Object> toUserMap(UserEntity u) {
        List<String> codes = userSubjects.findByIdUserId(u.id).stream()
                .map(s -> s.id.subjectCode)
                .toList();
        return Map.of(
                "id", u.id,
                "username", u.username,
                "full_name", u.fullName,
                "role", u.role,
                "is_active", u.active,
                "must_change_password", u.mustChangePassword,
                "subject_codes", codes
        );
    }

    @GetMapping("/users")
    public ResponseEntity<?> listUsers(@RequestHeader(value = "Authorization", required = false) String auth) {
        JWTClaimsSet claims = verifyAdmin(auth);
        ResponseEntity<?> err = guardAdmin(claims);
        if (err != null) return err;

        return ResponseEntity.ok(users.findAll().stream().map(this::toUserMap).toList());
    }

    @PostMapping("/users")
    @Transactional
    public ResponseEntity<?> createUser(
            @RequestHeader(value = "Authorization", required = false) String auth,
            @Valid @RequestBody CreateUserRequest req
    ) {
        JWTClaimsSet claims = verifyAdmin(auth);
        ResponseEntity<?> err = guardAdmin(claims);
        if (err != null) return err;

        String uname = req.username().trim().toLowerCase();
        String email = (req.email() == null || req.email().isBlank()) ? null : req.email().trim().toLowerCase();
        if (users.findByUsernameIgnoreCaseOrEmailIgnoreCase(uname, email == null ? uname : email).isPresent()) {
            return ResponseEntity.status(HttpStatus.CONFLICT)
                    .body(Map.of("detail", "Username hoặc email đã tồn tại"));
        }

        UserEntity u = new UserEntity();
        u.id = UUID.randomUUID().toString();
        u.username = uname;
        u.email = email;
        u.fullName = req.full_name().trim();
        u.passwordHash = passwordEncoder.encode(req.password());
        u.role = req.role();
        u.active = true;
        u.mustChangePassword = true;
        users.save(u);

        String adminId = claims.getSubject();
        if (req.subject_codes() != null) {
            for (String code : req.subject_codes()) {
                if (code != null && !code.isBlank()) {
                    userSubjects.save(new UserSubjectEntity(u.id, code.trim(), adminId));
                }
            }
        }

        return ResponseEntity.status(HttpStatus.CREATED).body(toUserMap(u));
    }

    @PutMapping("/users/{userId}/subjects")
    @Transactional
    public ResponseEntity<?> assignSubjects(
            @RequestHeader(value = "Authorization", required = false) String auth,
            @PathVariable String userId,
            @RequestBody AssignSubjectsRequest req
    ) {
        JWTClaimsSet claims = verifyAdmin(auth);
        ResponseEntity<?> err = guardAdmin(claims);
        if (err != null) return err;

        var userOpt = users.findById(userId);
        if (userOpt.isEmpty()) {
            return ResponseEntity.status(HttpStatus.NOT_FOUND)
                    .body(Map.of("detail", "Không tìm thấy người dùng"));
        }

        userSubjects.deleteByIdUserId(userId);
        String adminId = claims.getSubject();
        if (req.subject_codes() != null) {
            for (String code : req.subject_codes()) {
                if (code != null && !code.isBlank()) {
                    userSubjects.save(new UserSubjectEntity(userId, code.trim(), adminId));
                }
            }
        }

        return ResponseEntity.ok(toUserMap(userOpt.get()));
    }
}