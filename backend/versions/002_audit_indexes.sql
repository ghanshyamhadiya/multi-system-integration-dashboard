CREATE INDEX IF NOT EXISTS ix_login_attempt_actor ON audit_history(action, outcome, actor, timestamp);
CREATE INDEX IF NOT EXISTS ix_login_attempt_client ON audit_history(action, outcome, detail, timestamp);
