-- 0002 · OAuth 身份表
--
-- 把「第三方账号 → 本站用户」的映射单独存一张表，
-- users 表保持原样（OAuth 用户的 password_hash 为空字符串）。

CREATE TABLE IF NOT EXISTS oauth_identities (
    provider TEXT NOT NULL,
    subject TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    email TEXT DEFAULT '',
    login TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    PRIMARY KEY (provider, subject)
);

CREATE INDEX IF NOT EXISTS oauth_identities_user ON oauth_identities(user_id);
