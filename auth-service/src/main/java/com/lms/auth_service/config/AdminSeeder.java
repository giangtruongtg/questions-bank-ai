package com.lms.auth_service.config;

import java.util.UUID; 

import org.springframework.boot.CommandLineRunner;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Component;

import com.lms.auth_service.entity.UserEntity;
import com.lms.auth_service.repository.UserRepository;

@Component
public class AdminSeeder implements CommandLineRunner {

    private final UserRepository users;
    private final PasswordEncoder passwordEncoder;

    public AdminSeeder(UserRepository users, PasswordEncoder passwordEncoder) {
        this.users = users;
        this.passwordEncoder = passwordEncoder;
    }

    @Override
    public void run(String... args) {
        String rawPass = System.getenv("SEED_ADMIN_PASSWORD");
        if (rawPass == null || rawPass.isBlank()) {
            return;
        }
        if (users.findByUsernameIgnoreCaseOrEmailIgnoreCase("admin", "admin").isPresent()) {
            return;
        }
        UserEntity admin = new UserEntity();
        admin.id = UUID.randomUUID().toString();
        admin.username = "admin";
        admin.email = "admin@local.lms";
        admin.fullName = "Quan tri vien";
        admin.passwordHash = passwordEncoder.encode(rawPass);
        admin.role = "ADMIN";
        admin.active = true;
        admin.mustChangePassword = false;
        users.save(admin);
        System.out.println(">>> Da tao tai khoan ADMIN mau (username: admin)");
    }
}