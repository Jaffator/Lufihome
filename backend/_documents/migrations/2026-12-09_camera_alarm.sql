-- Camera alarm driven by zones and the manual switch (issue #16). Run before deploying the code.

-- manual switch hlídá / nehlídá: NULL = the zone decides, 1 = guards, 0 = does not.
-- Reset when one of the camera's zones is secured or unsecured.
ALTER TABLE Cameras ADD COLUMN IF NOT EXISTS ManualOverride TINYINT NULL DEFAULT NULL;

-- who switched a camera by hand and when (the shared event log comes in #19)
CREATE TABLE IF NOT EXISTS CameraLog (
    CameraLogID INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    CameraID INT NOT NULL,
    CameraName VARCHAR(50) NULL,
    UserName VARCHAR(50) NOT NULL,
    Action VARCHAR(10) NOT NULL,  -- 'on' / 'off'
    TimeStamp DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
