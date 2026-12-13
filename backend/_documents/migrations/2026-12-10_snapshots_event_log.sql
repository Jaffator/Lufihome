-- Alarm snapshots and one log of all events (issue #19). Safe to run twice.

-- AlarmEventLog becomes the one log: Type says what happened (modules/event_log)
ALTER TABLE AlarmEventLog ADD COLUMN IF NOT EXISTS Type VARCHAR(32) NOT NULL DEFAULT 'alarm' AFTER AlarmEventID;
ALTER TABLE AlarmEventLog ADD COLUMN IF NOT EXISTS CameraID INT NULL DEFAULT NULL AFTER SensorName;
ALTER TABLE AlarmEventLog ADD COLUMN IF NOT EXISTS UserName VARCHAR(100) NULL DEFAULT NULL AFTER CameraID;
ALTER TABLE AlarmEventLog ADD COLUMN IF NOT EXISTS Detail VARCHAR(255) NULL DEFAULT NULL AFTER UserName;
ALTER TABLE AlarmEventLog MODIFY AreaName TEXT NULL;
ALTER TABLE AlarmEventLog MODIFY SensorName TEXT NULL;
CREATE INDEX IF NOT EXISTS idx_eventlog_time ON AlarmEventLog (TimeStamp);

-- the camera switch log moves into it (CameraLog stays, no longer written)
INSERT INTO AlarmEventLog (Type, AreaName, SensorName, CameraID, UserName, Detail, TimeStamp)
SELECT 'camera_guard', NULL, CameraName, CameraID, UserName, Action, TimeStamp FROM CameraLog
WHERE Action IN ('on', 'off')
  AND NOT EXISTS (SELECT 1 FROM AlarmEventLog e WHERE e.Type = 'camera_guard'
                  AND e.CameraID = CameraLog.CameraID AND e.TimeStamp = CameraLog.TimeStamp);
INSERT INTO AlarmEventLog (Type, AreaName, SensorName, CameraID, UserName, Detail, TimeStamp)
SELECT CONCAT('camera_', Action), NULL, CameraName, CameraID, NULL, NULL, TimeStamp FROM CameraLog
WHERE Action IN ('offline', 'online')
  AND NOT EXISTS (SELECT 1 FROM AlarmEventLog e WHERE e.Type = CONCAT('camera_', CameraLog.Action)
                  AND e.CameraID = CameraLog.CameraID AND e.TimeStamp = CameraLog.TimeStamp);

-- snapshots of an alarm: files in SNAPSHOT_DIR, Path NULL = could not be taken
CREATE TABLE IF NOT EXISTS AlarmSnapshots (
    Id CHAR(36) CHARACTER SET ascii NOT NULL PRIMARY KEY,
    AlarmEventLogId INT NOT NULL,
    CameraId INT NOT NULL,
    Seq TINYINT NOT NULL,
    Path VARCHAR(255) NULL DEFAULT NULL,
    TakenAt DATETIME NOT NULL,
    INDEX idx_snapshot_event (AlarmEventLogId),
    INDEX idx_snapshot_taken (TakenAt)
);

-- days to keep snapshots, 0 = forever (Setting -> Others)
INSERT INTO Setting (Name, Value)
SELECT 'SnapshotRetentionDays', '90' FROM DUAL
WHERE NOT EXISTS (SELECT 1 FROM Setting WHERE Name = 'SnapshotRetentionDays');
