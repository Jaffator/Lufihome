"""One log of everything that happened (issue #19, decided in #10 point 12).

AlarmEventLog holds alarms and, since #19, every other event that is also
notified: its Type says which. UserName is who did it (None for LufiHome
itself), CameraID the camera it is about, Detail what else it needs.
Alarms and alerts count as unread for every user (the badge in the menu);
the rest is in the log only.
"""
from modules import query

ALARM = 'alarm'                    # AreaName, SensorName, CameraID (camera motion)
CAMERA_OFFLINE = 'camera_offline'  # SensorName = camera name, CameraID
CAMERA_ONLINE = 'camera_online'    # SensorName = camera name, CameraID
ARM_FAILED = 'arm_failed'          # Detail = reason, CameraID when about a camera
CAMERA_GUARD = 'camera_guard'      # SensorName = camera name, CameraID, UserName, Detail 'on' / 'off'
ARMED = 'armed'                    # AreaName = 'Celý dům' or the zones, UserName
DISARMED = 'disarmed'              # as ARMED
DISK_LOW = 'disk_low'              # Detail = how many oldest snapshots were deleted early

TYPES = (ALARM, CAMERA_OFFLINE, CAMERA_ONLINE, ARM_FAILED, CAMERA_GUARD, ARMED, DISARMED, DISK_LOW)
UNREAD = (CAMERA_OFFLINE, CAMERA_ONLINE, ARM_FAILED)  # alerts; alarms are marked by LoopAlarmEvent
GUARDED = ('secured', 'alert')  # a zone in alert is still armed
WHOLE_HOUSE = 'Celý dům'
REMOTE_KEY = 'klíčenka'  # who armed / disarmed: the wireless remote


def record(kind, areaName=None, sensorName=None, cameraID=None, userName=None, detail=None):
    """Log one event; its AlarmEventID, or None when it could not be written. Never raises."""
    try:
        eventID = query.insert_Event(kind, areaName, sensorName, cameraID, userName, detail)
    except Exception as err:
        print(f'Event {kind} not logged: {err!r}')
        return None
    if kind in UNREAD:
        try:
            for user in query.get_allUsers():
                query.set_unreadMsg(user['UserName'], 'alarm', eventID)
            from web import SocketIO_events
            SocketIO_events.broadcast_updatedAlarmEvent()
        except Exception as err:
            print(f'Event {kind} not marked unread: {err!r}')
    return eventID


def arming_changes(before, after):
    """[(armed?, label)] between two zone lists: armed first, then disarmed.

    before: {AreaID: Status}; after: rows of Areas. The label is 'Celý dům'
    when every zone (of more than one) ends up armed, or disarmed, else the
    changed zones' names. An alarm (secured -> alert) is no change.
    """
    armed, disarmed = [], []
    for area in after:
        was, now = before.get(area['AreaID']), area['Status']
        if (was in GUARDED) != (now in GUARDED):
            (armed if now in GUARDED else disarmed).append(area['AreaName'])
    changes = []
    for names, guarded in ((armed, True), (disarmed, False)):
        if names:
            everything = all((a['Status'] in GUARDED) == guarded for a in after)
            changes.append((guarded, WHOLE_HOUSE if everything and len(after) > 1 else ', '.join(names)))
    return changes


def zones_changed(before, userName=None):
    """Log arming / disarming: call after zones changed, with {AreaID: Status}
    taken before (None: unknown, nothing logged). Never raises."""
    if before is None:
        return
    try:
        changes = arming_changes(before, query.get_Areas())
    except Exception as err:
        print(f'Arming not logged: {err!r}')
        return
    for guarded, label in changes:
        record(ARMED if guarded else DISARMED, areaName=label, userName=userName)
