-- Khởi tạo schema `auth` và 2 role tách quyền cho Question Bank AI.
-- QUAN TRỌNG: Thay 2 mật khẩu CHANGE_ME_* trước khi chạy ở môi trường thật.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'auth_user') THEN
        CREATE ROLE auth_user WITH LOGIN PASSWORD 'CHANGE_ME_AUTH_PASSWORD';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'qbank_user') THEN
        CREATE ROLE qbank_user WITH LOGIN PASSWORD 'CHANGE_ME_QBANK_PASSWORD';
    END IF;
END
$$;

CREATE SCHEMA IF NOT EXISTS auth AUTHORIZATION auth_user;

-- 1. Tài khoản người dùng
CREATE TABLE IF NOT EXISTS auth.users (
    id                    TEXT PRIMARY KEY,
    username              TEXT NOT NULL UNIQUE,
    email                 TEXT UNIQUE,
    full_name             TEXT NOT NULL,
    password_hash         TEXT NOT NULL,
    role                  TEXT NOT NULL CHECK (role IN ('ADMIN', 'HEAD', 'LECTURER')),
    is_active             BOOLEAN NOT NULL DEFAULT TRUE,
    must_change_password  BOOLEAN NOT NULL DEFAULT TRUE,
    failed_login_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until          TIMESTAMPTZ,
    last_login_at         TIMESTAMPTZ,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Phân công học phần theo từng tài khoản
CREATE TABLE IF NOT EXISTS auth.user_subjects (
    user_id      TEXT NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    subject_code TEXT NOT NULL,
    assigned_by  TEXT REFERENCES auth.users(id) ON DELETE SET NULL,
    assigned_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, subject_code)
);

-- 3. Refresh token (chỉ lưu hash SHA-256, hỗ trợ rotation & phát hiện tái sử dụng)
CREATE TABLE IF NOT EXISTS auth.refresh_tokens (
    id             TEXT PRIMARY KEY,
    user_id        TEXT NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    token_hash     VARCHAR(64) NOT NULL UNIQUE,
    family_id      TEXT NOT NULL,
    remember_me    BOOLEAN NOT NULL DEFAULT FALSE,
    expires_at     TIMESTAMPTZ NOT NULL,
    revoked_at     TIMESTAMPTZ,
    replaced_by_id TEXT,
    ip_address     TEXT,
    user_agent     TEXT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_refresh_tokens_user_id ON auth.refresh_tokens(user_id);
CREATE INDEX IF NOT EXISTS idx_refresh_tokens_family_id ON auth.refresh_tokens(family_id);

-- 4. Nhật ký đăng nhập / đổi quyền
CREATE TABLE IF NOT EXISTS auth.auth_audit_logs (
    id         BIGSERIAL PRIMARY KEY,
    user_id    TEXT,
    event_type TEXT NOT NULL,
    ip_address TEXT,
    user_agent TEXT,
    detail     JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- View chỉ đọc để Python kiểm tra quyền theo học phần
CREATE OR REPLACE VIEW auth.v_user_subjects AS
SELECT us.user_id, u.username, u.role, u.is_active, us.subject_code
FROM auth.user_subjects us
JOIN auth.users u ON u.id = us.user_id;

-- Phân quyền: auth_user toàn quyền trong schema auth; qbank_user chỉ đọc view
GRANT USAGE, CREATE ON SCHEMA auth TO auth_user;
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA auth TO auth_user;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA auth TO auth_user;

GRANT USAGE ON SCHEMA auth TO qbank_user;
GRANT SELECT ON auth.v_user_subjects TO qbank_user;