# import database
from modules import database
# import database
# -------------------------- write query --------------------------


def write_temp(sensorID, temp):
    database.write_query(
        "INSERT INTO TempLog (SensorID,Temperature) VALUES (%s, %s)", (sensorID, temp))


def set_newArea(AreaName):
    # Create new area in DB
    database.write_query(
        "INSERT INTO Areas (AreaName) VALUES (%s)", (AreaName,))
    # Get ID of new created area
    newAreaID = database.read_query(
        "SELECT AreaID FROM Areas Where AreaName = %s", False, (AreaName,))[0][0]
    return newAreaID


def update_AreaDefinition(SensorID, AreaID):
    result = database.write_query(
        "INSERT INTO AreaDefiniton (SensorID,AreaID) VALUES (%s,%s)", (SensorID, AreaID))
    return result


def set_newSensor(name, type, pin, deviceID):
    result = database.write_query(
        "INSERT INTO Sensors (Name,Type,DigitalPin,DeviceID) VALUES (%s, %s, %s, %s)", (name, type, pin, deviceID))
    return result


def set_newUser(username: str, email: str, passw, notifyAlert: int, notifyInfo: int, accounType: str):
    database.write_query(
        "INSERT INTO Users (UserName,email,Pass,NotifyAlert,NotifyInfo,AccountType) VALUES (%s, %s, %s, %s, %s, %s)",
        (username, email, passw, notifyAlert, notifyInfo, accounType))


def update_Sensor(name, type, pin, id):
    database.write_query(
        "UPDATE Sensors SET Name=(%s),Type=(%s),DigitalPin=(%s) WHERE SensorID=(%s)", (name, type, pin, id))


def update_User_Pass(passw, userid):
    database.write_query(
        "UPDATE Users SET Pass=(%s) WHERE UserID=(%s)", (passw, userid))
    # a new password logs the user out on every device
    bump_TokenVersion(userid)


def bump_TokenVersion(userid):
    database.write_query(
        "UPDATE Users SET TokenVersion = TokenVersion + 1 WHERE UserID=(%s)", (userid,))


def update_User(name, email, notifyAlert, notifyInfo, accounttype, userid):
    database.write_query(
        "UPDATE Users SET UserName=(%s),email=(%s),NotifyAlert=(%s),NotifyInfo=(%s),AccountType=(%s) WHERE UserID=(%s)",
        (name, email, notifyAlert, notifyInfo, accounttype, userid))


def update_Output(name, type, pin, id):
    database.write_query(
        "UPDATE Outputs SET Name=(%s),Type=(%s),DigitalPin=(%s) WHERE OutputID=(%s)", (name, type, pin, id))


def set_newOutput(name, type, pin):
    database.write_query(
        "INSERT INTO Outputs (Name,Type,DigitalPin) VALUES (%s, %s, %s)", (name, type, pin))


def delete_Output(id):
    database.write_query(
        "DELETE FROM Outputs WHERE OutputID=%s", (id,))


def delete_User(userid):
    database.write_query(
        "DELETE FROM PushSubscriptions WHERE UserID=%s", (userid,))
    database.write_query(
        "DELETE FROM Users WHERE UserID=%s", (userid,))


def delete_AreaDef(AreaID):
    database.write_query(
        "DELETE FROM AreaDefiniton WHERE AreaID=%s", (AreaID,))


def delete_Area(id):
    database.write_query(
        "DELETE FROM Areas WHERE AreaID=%s", (id,))


def delete_Sensor(id):
    database.write_query(
        "DELETE FROM Sensors WHERE SensorID=%s", (id,))


def set_Alert_Log(sensorID, areaID, cameraID=None):
    """Log an alarm; returns its AlarmEventID (the notification opens it).

    cameraID: the camera whose motion raised it (issue #19).
    """
    # by SensorID, not by pin: camera motion sensors have no GPIO pin
    return database.insert_query(
        """INSERT INTO AlarmEventLog(Type, AreaName, SensorName, CameraID, TimeStamp) VALUES
        ('alarm', (SELECT AreaName FROM Areas WHERE AreaID = %s),
        (SELECT Name FROM Sensors WHERE SensorID = %s), %s, CURRENT_TIMESTAMP())""", (areaID, sensorID, cameraID))


def insert_Event(type, areaName, sensorName, cameraID, userName, detail):
    """Any other event of the one log (modules/event_log); returns its AlarmEventID."""
    return database.insert_query(
        """INSERT INTO AlarmEventLog(Type, AreaName, SensorName, CameraID, UserName, Detail, TimeStamp)
        VALUES (%s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP())""",
        (type, areaName, sensorName, cameraID, userName, detail))


def get_EventLog(start, end, alarmsOnly):
    """Events between two datetimes, newest first; alarms with their snapshot count
    and first snapshot (issue #19)."""
    return database.read_query(
        """SELECT e.*,
            (SELECT COUNT(*) FROM AlarmSnapshots s
             WHERE s.AlarmEventLogId = e.AlarmEventID AND s.Path IS NOT NULL) AS Snapshots,
            (SELECT s.Id FROM AlarmSnapshots s
             WHERE s.AlarmEventLogId = e.AlarmEventID AND s.Path IS NOT NULL
             ORDER BY s.Seq, s.CameraId LIMIT 1) AS FirstSnapshot
        FROM AlarmEventLog e
        WHERE e.TimeStamp BETWEEN %s AND %s""" + (" AND e.Type = 'alarm'" if alarmsOnly else "") + """
        ORDER BY e.TimeStamp DESC, e.AlarmEventID DESC""", True, (start, end))


def get_Event(eventID):
    result = database.read_query(
        "SELECT * FROM AlarmEventLog WHERE AlarmEventID = %s", True, (eventID,))
    return result[0] if result else None


# -------------------------- alarm snapshots (issue #19) --------------------------


def insert_AlarmSnapshot(id, eventID, cameraID, seq, path, takenAt):
    database.write_query(
        """INSERT INTO AlarmSnapshots (Id, AlarmEventLogId, CameraId, Seq, Path, TakenAt)
        VALUES (%s, %s, %s, %s, %s, %s)""", (id, eventID, cameraID, seq, path, takenAt))


def get_AlarmSnapshot(id):
    result = database.read_query(
        "SELECT * FROM AlarmSnapshots WHERE Id = %s", True, (id,))
    return result[0] if result else None


def get_AlarmSnapshots(eventID):
    """An alarm's snapshots with their camera's current name (None: deleted)."""
    return database.read_query(
        """SELECT s.*, c.Name AS CameraName FROM AlarmSnapshots s
        LEFT JOIN Cameras c ON c.CameraID = s.CameraId
        WHERE s.AlarmEventLogId = %s ORDER BY s.CameraId, s.Seq""", True, (eventID,))


def get_AlarmSnapshots_before(cutoff):
    return database.read_query(
        "SELECT * FROM AlarmSnapshots WHERE TakenAt < %s", True, (cutoff,))


def get_AlarmSnapshots_oldest(limit):
    return database.read_query(
        "SELECT * FROM AlarmSnapshots ORDER BY TakenAt LIMIT %s", True, (int(limit),))


def delete_AlarmSnapshots(ids):
    ids = list(ids)
    for i in range(0, len(ids), 100):
        chunk = ids[i:i + 100]
        database.write_query(
            "DELETE FROM AlarmSnapshots WHERE Id IN (%s)" % ', '.join(['%s'] * len(chunk)), tuple(chunk))


def set_Actual_areaStatus(areaID, status):
    database.write_query(
        "UPDATE Areas SET Status= %s  WHERE AreaID= %s", (status, areaID))


def update_AreaName(AreaName, AreaID):
    database.write_query(
        "UPDATE Areas SET AreaName=%s WHERE AreaID= %s", (AreaName, AreaID))


def update_Areas(AreaID, AreaName, Secured, Status):
    database.write_query(
        "UPDATE Areas SET AreaName=%s, Switch=%s, Status=%s  WHERE AreaID= %s", (AreaName, Secured, Status, AreaID))


def delete_all_Nightmode():
    result = database.write_query(
        "TRUNCATE TABLE Nightmode", None)
    return result


def delete_area_Nightmode(AreaID):
    result = database.write_query(
        "DELETE FROM Nightmode WHERE AreaID=%s", (AreaID,))
    return result


def set_Nightmode(AreaID):
    result = database.write_query(
        "INSERT INTO Nightmode (AreaID) VALUES (%s)", (AreaID,))
    return result

# -------------------------- read query --------------------------


# Temperature is a FLOAT column: a parametrized query reads it in the binary
# protocol as single precision (19.9 -> 19.899999618...), so round it in SQL.
_TEMPLOG_COLUMNS = "TempLogID, SensorID, DateTime, ROUND(Temperature, 2) AS Temperature"


def get_last_temp(sensorID: int):
    result = database.read_query(
        "SELECT " + _TEMPLOG_COLUMNS + " FROM TempLog WHERE SensorID=%s ORDER BY DateTime DESC LIMIT 1",
        True, (sensorID,))
    return result[0]


def get_temp_record(sensorID: int):
    result = database.read_query(
        "SELECT " + _TEMPLOG_COLUMNS + " FROM TempLog WHERE SensorID=%s AND DateTime >= NOW() - INTERVAL 12 HOUR",
        True, (sensorID,))
    return result


def get_Nightmode():
    result = database.read_query(
        "SELECT * FROM `Nightmode`", True)
    return result


def get_AllInputs():
    result = database.read_query("SELECT * FROM Inputs", True)
    return result


def get_AllOutputs():
    result = database.read_query("SELECT * FROM Outputs", True)
    return result


def get_Outputs(Name):
    result = database.read_query(
        "SELECT * FROM Outputs WHERE Name = %s", True, (Name,))
    return result


def get_default(sql_message):
    result = database.read_query(sql_message, True)
    return result


def set_unreadMsg(username, type, eventID):
    database.write_query(
        "INSERT INTO UnreadMsg (userName,type,eventID) VALUES (%s,%s,%s)", (username, type, eventID))


def get_unreadMsg(username, type):
    result = database.read_query(
        "SELECT COUNT(*) FROM UnreadMsg WHERE userName=%s AND type=%s", True, (username, type))
    return result[0]["COUNT(*)"]


def get_unreadMsg_dates(username, type):
    result = database.read_query(
        "SELECT TimeStamp FROM AlarmEventLog WHERE AlarmEventID IN (SELECT eventID FROM UnreadMsg WHERE userName = %s AND type=%s)", True, (username, type))
    return result


def delete_unreadAlarmMsg(username, type):
    database.write_query(
        "DELETE FROM UnreadMsg WHERE userName = %s AND type = %s", (username, type))


def get_AlarmLog(startDate, endDate):
    # startDate = "2023-07-15 00:00:00"
    # endDate = "2023-07-30 00:00:00"
    result = database.read_query(
        "SELECT * FROM AlarmEventLog WHERE TimeStamp BETWEEN %s AND %s ORDER BY TimeStamp DESC", True, (startDate, endDate))
    return result


def get_LastAlarmLog():
    lastlog = database.read_query(
        "SELECT AreaName, SensorName, Datetime FROM AlarmEventLog ORDER BY DateTime DESC LIMIT 1", None)
    location = lastlog[0][0] + ":" + " " + lastlog[0][0]
    dateTime = str(lastlog[0][2])
    return location, dateTime


def get_AreasStatus():
    result = database.read_query(
        "SELECT AreaID, Status FROM Areas", True)
    return result
    # return json.dumps(result)


def get_Setting(settingName):
    result = database.read_query(
        "SELECT * FROM Setting WHERE Name = %s", True, (settingName,))
    return result


def get_allSetting():
    result = database.read_query("SELECT * FROM Setting", True)
    return result


def set_Setting(name, value):
    result = database.write_query(
        "UPDATE Setting SET Value = (%s) WHERE Name = (%s)", (value, name))
    return result


def set_Output(name, value):
    result = database.write_query(
        "UPDATE Outputs SET Name = (%s) WHERE Name = (%s)", (value, name))
    return result


def get_Areas():
    result = database.read_query("SELECT * FROM `Areas`", True)
    return result


def get_AreasName():
    result = database.read_query("SELECT AreaName FROM `Areas`", True)
    return result


def get_AreaName_byID(AreaID):
    result = database.read_query(
        "SELECT AreaName FROM `Areas` WHERE AreaID = %s", True, (AreaID,))
    return result


def get_AreaStatus_byID(AreaID):
    result = database.read_query(
        "SELECT Status FROM `Areas` WHERE AreaID = %s", False, (AreaID,))
    return result


def get_LogSensorsGPIOpin():
    result = database.read_query(
        "Select DigitalPin FROM Sensors WHERE SensorID IN (SELECT SensorID FROM SensorContinuosLogDefiniton)", None)
    return result


def get_AllSensorsGPIOpin():
    result = database.read_query(
        "SELECT DigitalPin FROM Sensors WHERE Type IN ('pir', 'magnet', 'remote alarm ON','remote alarm OFF')", True)
    return result


def get_AllSensorsNameType():
    result = database.read_query("SELECT Name, Type FROM Sensors", True)
    return result


# def get_AreasSensorsPIN(areaName):
#     result = database.convertListOfTuplesto_List(database.read_query(
#         """SELECT DigitalPin FROM Sensors Where SensorId IN
#             (SELECT SensorID FROM AreaDefiniton WHERE AreaID IN
#             (SELECT AreaID FROM Areas WHERE AreaName = '%s'));""" % areaName, None))
#     return result


def get_AreaName_by_pin(pin_number):
    result = database.read_query(
        """SELECT AreaName FROM Areas Where AreaID IN
            (SELECT AreaID FROM AreaDefiniton WHERE SensorID IN
            (SELECT SensorID FROM Sensors WHERE DigitalPin = %s))""", False, (pin_number,))
    return result[0][0]


def get_areaID_by_pin(pin_number):
    result = database.read_query("""SELECT AreaID FROM Areas Where AreaID IN
            (SELECT AreaID FROM AreaDefiniton WHERE SensorID IN
            (SELECT SensorID FROM Sensors WHERE DigitalPin = %s))""", False, (pin_number,))
    return result[0][0]


def get_sensor_name_by_pin(pin_number):
    result = database.read_query(
        "SELECT Name FROM Sensors Where DigitalPin = %s", True, (pin_number,))
    return result[0]['Name']


def get_sensor_type_by_pin(pin_number):
    result = database.read_query(
        "SELECT Type FROM Sensors Where DigitalPin = %s", True, (pin_number,))
    return result[0]['Type']


def get_pin_by_sensorName(SensorName):
    result = database.read_query(
        "SELECT DigitalPin FROM Sensors Where Name = %s", False, (SensorName,))
    return result[0][0]


def get_pin_by_sensorID(sensorID):
    result = database.read_query(
        "SELECT DigitalPin FROM Sensors WHERE SensorID = %s", True, (int(sensorID),))
    return result[0]['DigitalPin']


def get_sensorID_by_pin(pin_number):
    result = database.read_query(
        "SELECT SensorID FROM Sensors Where DigitalPin = %s", True, (pin_number,))
    return result[0]


def get_sensor_name_by_id(sensorID):
    result = database.read_query(
        "SELECT Name FROM Sensors WHERE SensorID = %s", True, (sensorID,))
    return result[0]['Name']


def get_sensor_type_by_id(sensorID):
    result = database.read_query(
        "SELECT Type FROM Sensors WHERE SensorID = %s", True, (sensorID,))
    return result[0]['Type'] if result else None


def get_sensorID_by_name(name):
    result = database.read_query(
        "SELECT SensorID FROM Sensors Where Name = %s", False, (name,))
    return result[0][0]


def get_sensor_by_type(type):
    result = database.read_query(
        "SELECT * FROM Sensors Where Type = %s", True, (type,))
    return result


def get_sensorsNames_AreasDefition(AreaName):
    result = database.convertListOfTuplesto_List(database.read_query(
        """SELECT Name FROM Sensors Where SensorId IN
            (SELECT SensorID FROM AreaDefiniton WHERE AreaID IN
            (SELECT AreaID FROM Areas WHERE AreaName = %s))""", False, (AreaName,)))
    return result


def get_AreaDefiniton():
    result = database.read_query("SELECT * FROM AreaDefiniton", True)
    return result


def get_AllSensor():
    result = database.read_query(
        "SELECT * FROM Sensors WHERE NOT Type = 'temp'", True)
    return result


def get_allUsers():
    result = database.read_query(
        "SELECT * FROM Users", True)
    return result


def get_User(userName):
    result = database.read_query(
        "SELECT * FROM Users WHERE UserName = %s", True, (userName,))
    return result

# def update_Area(name, id):
#     database.write_query(
#         "UPDATE Areas SET AreaName=(%s) WHERE AreaID=(%s)", (name, id))


# -------------------------- cameras --------------------------
# Camera account (Username, Password) is stored Fernet-encrypted.


def get_Cameras():
    return database.read_query(
        "SELECT * FROM Cameras ORDER BY CameraID", True)


def get_Camera(cameraID):
    result = database.read_query(
        "SELECT * FROM Cameras WHERE CameraID = %s", True, (cameraID,))
    return result[0] if result else None


def insert_Camera(name, host, username, password, sensorID):
    cameraID = database.insert_query(
        "INSERT INTO Cameras (Name, Host, Username, Password, SensorID) VALUES (%s, %s, %s, %s, %s)",
        (name, host, username, password, sensorID))
    database.write_query(
        "UPDATE Cameras SET StreamID = %s WHERE CameraID = %s", ('cam%d' % cameraID, cameraID))
    return cameraID


def update_Camera(cameraID, name, host, username, password):
    database.write_query(
        "UPDATE Cameras SET Name=%s, Host=%s, Username=%s, Password=%s WHERE CameraID=%s",
        (name, host, username, password, cameraID))


def delete_Camera(cameraID):
    database.write_query(
        "DELETE FROM Cameras WHERE CameraID = %s", (cameraID,))


def insert_virtual_Sensor(name, type):
    """Sensor without a GPIO pin (camera motion); returns its SensorID."""
    return database.insert_query(
        "INSERT INTO Sensors (Name, Type, DigitalPin, DeviceID) VALUES (%s, %s, NULL, 0)", (name, type))


def update_Sensor_Name(sensorID, name):
    database.write_query(
        "UPDATE Sensors SET Name = %s WHERE SensorID = %s", (name, sensorID))


def get_AreaIDs_by_sensorID(sensorID):
    result = database.read_query(
        "SELECT AreaID FROM AreaDefiniton WHERE SensorID = %s", True, (sensorID,))
    return [row['AreaID'] for row in result]


def set_Sensor_Areas(sensorID, areaIDs):
    database.write_query(
        "DELETE FROM AreaDefiniton WHERE SensorID = %s", (sensorID,))
    for areaID in areaIDs:
        update_AreaDefinition(sensorID, areaID)


def set_Camera_ManualOverride(cameraID, value):
    """Manual switch: None = the zone decides, 1 = guards, 0 = does not."""
    database.write_query(
        "UPDATE Cameras SET ManualOverride = %s WHERE CameraID = %s", (value, cameraID))


def set_Camera_LastMotion(cameraID, when):
    """Last motion the camera reported (issue #17)."""
    database.write_query(
        "UPDATE Cameras SET LastMotion = %s WHERE CameraID = %s", (when, cameraID))


# -------------------------- Web Push devices (issue #18) --------------------------


def get_PushSubscriptions_by_user(userID):
    return database.read_query(
        "SELECT * FROM PushSubscriptions WHERE UserID = %s ORDER BY Id", True, (userID,))


def get_PushSubscription_counts():
    """{UserID: number of devices}"""
    rows = database.read_query(
        "SELECT UserID, COUNT(*) AS N FROM PushSubscriptions GROUP BY UserID", True)
    return {r['UserID']: r['N'] for r in rows}


def upsert_PushSubscription(userID, endpoint, p256dh, auth, deviceName):
    """The same browser subscribing again updates its row (and moves to userID)."""
    database.write_query(
        """INSERT INTO PushSubscriptions (UserID, Endpoint, P256dh, Auth, DeviceName, CreatedAt)
        VALUES (%s, %s, %s, %s, %s, CURRENT_TIMESTAMP())
        ON DUPLICATE KEY UPDATE UserID = VALUES(UserID), P256dh = VALUES(P256dh),
        Auth = VALUES(Auth), DeviceName = VALUES(DeviceName)""",
        (userID, endpoint, p256dh, auth, deviceName))


def delete_PushSubscription(subID, userID):
    database.write_query(
        "DELETE FROM PushSubscriptions WHERE Id = %s AND UserID = %s", (subID, userID))


def delete_PushSubscription_by_endpoint(endpoint):
    database.write_query(
        "DELETE FROM PushSubscriptions WHERE Endpoint = %s", (endpoint,))


def set_PushSubscription_success(endpoint, when):
    database.write_query(
        "UPDATE PushSubscriptions SET LastSuccessAt = %s WHERE Endpoint = %s", (when, endpoint))
