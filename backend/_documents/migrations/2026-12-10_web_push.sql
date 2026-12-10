-- Web Push instead of Pushbullet (issue #18). Run together with deploying the
-- code: it drops the Pushbullet columns the old code still reads.

-- one row per browser (device) that allowed notifications; a user may have many
CREATE TABLE IF NOT EXISTS PushSubscriptions (
    Id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    UserID INT NOT NULL,
    Endpoint VARCHAR(500) CHARACTER SET ascii NOT NULL UNIQUE,
    P256dh VARCHAR(255) NOT NULL,
    Auth VARCHAR(255) NOT NULL,
    DeviceName VARCHAR(100) NOT NULL,
    CreatedAt DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    LastSuccessAt DATETIME NULL DEFAULT NULL,
    INDEX idx_push_user (UserID)
);

-- Two switches replace SendMsg: alerts (default on) and info (default off).
-- Whoever received Pushbullet messages keeps receiving alerts.
ALTER TABLE Users ADD COLUMN IF NOT EXISTS NotifyAlert TINYINT(1) NOT NULL DEFAULT 1;
ALTER TABLE Users ADD COLUMN IF NOT EXISTS NotifyInfo TINYINT(1) NOT NULL DEFAULT 0;
-- (on a second run this UPDATE fails, SendMsg being gone already: harmless)
UPDATE Users SET NotifyAlert = IF(SendMsg = 'yes', 1, 0);

-- Pushbullet is gone
ALTER TABLE Users DROP COLUMN IF EXISTS SendMsg;
ALTER TABLE Users DROP COLUMN IF EXISTS PushBulletToken;
