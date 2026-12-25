package com.lms.auth_service.entity;

import java.time.OffsetDateTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

@Entity
@Table(name = "users", schema = "auth")
public class UserEntity {

    @Id
    public String id;

    @Column(nullable = false, unique = true)
    public String username;

    @Column(unique = true)
    public String email;

    @Column(name = "full_name", nullable = false)
    public String fullName;

    @Column(name = "password_hash", nullable = false)
    public String passwordHash;

    @Column(nullable = false)
    public String role; // ADMIN, HEAD, LECTURER

    @Column(name = "is_active", nullable = false)
    public boolean active = true;

    @Column(name = "must_change_password", nullable = false)
    public boolean mustChangePassword = true;

    @Column(name = "failed_login_attempts", nullable = false)
    public int failedLoginAttempts = 0;

    @Column(name = "locked_until")
    public OffsetDateTime lockedUntil;

    @Column(name = "last_login_at")
    public OffsetDateTime lastLoginAt;
}