-- Cameras in Setting (issue #15). Run before deploying the code.
-- A camera is a row in Cameras plus a virtual motion sensor in Sensors
-- (Type 'Tapo', no GPIO pin) that joins zones via AreaDefiniton.

-- virtual sensors have no pin (check the current type with SHOW COLUMNS FROM Sensors)
ALTER TABLE Sensors MODIFY DigitalPin INT NULL;

CREATE TABLE IF NOT EXISTS Cameras (
    CameraID INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    Name VARCHAR(50) NOT NULL,
    Host VARCHAR(253) NOT NULL,
    -- camera account (RTSP/ONVIF), Fernet-encrypted with FERNET_KEY
    Username TEXT NOT NULL,
    Password TEXT NOT NULL,
    -- go2rtc stream name, cam<CameraID>
    StreamID VARCHAR(32) NULL UNIQUE,
    SensorID INT NOT NULL,
    CONSTRAINT fk_cameras_sensor FOREIGN KEY (SensorID) REFERENCES Sensors (SensorID)
);

-- TP-Link (Tapo) cloud account password for pytapo, Fernet-encrypted; set in Setting
INSERT INTO Setting (Name, Value)
SELECT 'TapoCloudPassword', '' FROM DUAL
WHERE NOT EXISTS (SELECT 1 FROM Setting WHERE Name = 'TapoCloudPassword');
