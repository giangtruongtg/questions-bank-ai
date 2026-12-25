package com.lms.auth_service.service;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.KeyFactory;
import java.security.interfaces.RSAPrivateKey;
import java.security.interfaces.RSAPublicKey;
import java.security.spec.PKCS8EncodedKeySpec;
import java.security.spec.X509EncodedKeySpec;
import java.time.Instant;
import java.util.Base64;
import java.util.Date;
import java.util.Map;
import java.util.UUID;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import com.lms.auth_service.entity.UserEntity;
import com.nimbusds.jose.JWSAlgorithm;
import com.nimbusds.jose.JWSHeader;
import com.nimbusds.jose.crypto.RSASSASigner;
import com.nimbusds.jose.crypto.RSASSAVerifier;
import com.nimbusds.jose.jwk.JWKSet;
import com.nimbusds.jose.jwk.RSAKey;
import com.nimbusds.jose.jwk.gen.RSAKeyGenerator;
import com.nimbusds.jwt.JWTClaimsSet;
import com.nimbusds.jwt.SignedJWT;

@Service
public class JwtService {

    private static final String KEY_ID = "lms-key-1";

    private final RSAKey rsaKey;
    private final String issuer;
    private final long accessMinutes;

    public JwtService(
            @Value("${app.jwt.issuer}") String issuer,
            @Value("${app.jwt.access-minutes}") long accessMinutes,
            @Value("${app.jwt.key-dir:keys}") String keyDir
    ) throws Exception {
        this.issuer = issuer;
        this.accessMinutes = accessMinutes;
        this.rsaKey = loadOrCreateKey(Path.of(keyDir));
    }

    private RSAKey loadOrCreateKey(Path dir) throws Exception {
        Path privatePath = dir.resolve("jwt-private.pem");
        Path publicPath = dir.resolve("jwt-public.pem");

        if (Files.exists(privatePath) && Files.exists(publicPath)) {
            RSAPrivateKey priv = readPrivateKey(privatePath);
            RSAPublicKey pub = readPublicKey(publicPath);
            return new RSAKey.Builder(pub)
                    .privateKey(priv)
                    .keyID(KEY_ID)
                    .algorithm(JWSAlgorithm.RS256)
                    .build();
        }

        RSAKey generated = new RSAKeyGenerator(2048)
                .keyID(KEY_ID)
                .algorithm(JWSAlgorithm.RS256)
                .generate();

        Files.createDirectories(dir);
        writePem(privatePath, "PRIVATE KEY", generated.toRSAPrivateKey().getEncoded());
        writePem(publicPath, "PUBLIC KEY", generated.toRSAPublicKey().getEncoded());
        return generated;
    }

    private void writePem(Path path, String type, byte[] encoded) throws Exception {
        String base64 = Base64.getMimeEncoder(64, new byte[]{'\n'}).encodeToString(encoded);
        String pem = "-----BEGIN " + type + "-----\n"
                + base64 + "\n"
                + "-----END " + type + "-----\n";
        Files.writeString(path, pem, StandardCharsets.UTF_8);
    }

    private byte[] decodePem(Path path, String type) throws Exception {
        String content = Files.readString(path, StandardCharsets.UTF_8)
                .replace("-----BEGIN " + type + "-----", "")
                .replace("-----END " + type + "-----", "")
                .replaceAll("\\s+", "");
        return Base64.getDecoder().decode(content);
    }

    private RSAPrivateKey readPrivateKey(Path path) throws Exception {
        byte[] bytes = decodePem(path, "PRIVATE KEY");
        return (RSAPrivateKey) KeyFactory.getInstance("RSA")
                .generatePrivate(new PKCS8EncodedKeySpec(bytes));
    }

    private RSAPublicKey readPublicKey(Path path) throws Exception {
        byte[] bytes = decodePem(path, "PUBLIC KEY");
        return (RSAPublicKey) KeyFactory.getInstance("RSA")
                .generatePublic(new X509EncodedKeySpec(bytes));
    }

    public String createAccessToken(UserEntity user) throws Exception {
        Instant now = Instant.now();
        Instant exp = now.plusSeconds(accessMinutes * 60);

        JWTClaimsSet claims = new JWTClaimsSet.Builder()
                .issuer(issuer)
                .subject(user.id)
                .issueTime(Date.from(now))
                .expirationTime(Date.from(exp))
                .jwtID(UUID.randomUUID().toString())
                .claim("username", user.username)
                .claim("role", user.role)
                .claim("token_type", "access")
                .build();

        SignedJWT jwt = new SignedJWT(
                new JWSHeader.Builder(JWSAlgorithm.RS256)
                        .keyID(rsaKey.getKeyID())
                        .build(),
                claims
        );
        jwt.sign(new RSASSASigner(rsaKey));
        return jwt.serialize();
    }

    public long getAccessExpiresInSeconds() {
        return accessMinutes * 60;
    }

    // Chỉ xuất Public Key để Python verify, KHÔNG bao giờ lộ Private Key
    public Map<String, Object> getPublicJwks() {
        return new JWKSet(rsaKey.toPublicJWK()).toJSONObject();
    }

    public JWTClaimsSet verifyAccessToken(String token) {
        try {
            SignedJWT jwt = SignedJWT.parse(token);
            boolean validSig = jwt.verify(new RSASSAVerifier(rsaKey.toRSAPublicKey()));
            if (!validSig) return null;

            JWTClaimsSet claims = jwt.getJWTClaimsSet();
            if (!issuer.equals(claims.getIssuer())) return null;
            if (!"access".equals(claims.getStringClaim("token_type"))) return null;
            Date exp = claims.getExpirationTime();
            if (exp == null || exp.before(new Date())) return null;

            return claims;
        } catch (Exception e) {
            return null;
        }
    }
}