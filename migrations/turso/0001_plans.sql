-- 0001 · 账号套餐字段
--
-- users.account_type / users.plan：审批通过后写入账号级套餐
-- access_applications.user_id：申请与账号绑定，避免按邮箱匹配
--
-- 旧库已存在这些列时，migrate_turso.py 会跳过对应的 ADD COLUMN。

ALTER TABLE users ADD COLUMN account_type TEXT NOT NULL DEFAULT 'personal';
ALTER TABLE users ADD COLUMN plan TEXT NOT NULL DEFAULT 'personal_free';
ALTER TABLE access_applications ADD COLUMN user_id INTEGER;
