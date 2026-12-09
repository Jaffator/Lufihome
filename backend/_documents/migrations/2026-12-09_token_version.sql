-- Persistent login: raising TokenVersion invalidates the user's refresh tokens
-- (password change, "Log out everywhere"). Safe to run before deploying the code.
ALTER TABLE Users ADD COLUMN IF NOT EXISTS TokenVersion INT NOT NULL DEFAULT 0;
