"""Tapo cameras (issue #15): Setting, the go2rtc streams and the Dashboard list.

A camera is a row in Cameras plus a virtual motion sensor in Sensors
(type 'Tapo', no GPIO pin), so it joins zones through AreaDefiniton and the
alarm log through SensorID like any other sensor. The camera account is
stored Fernet-encrypted; it only ever leaves the DB inside the RTSP URL sent
to go2rtc on localhost. go2rtc gets one stream per camera, named cam<CameraID>.
"""
import os
import re
import threading
import time
from datetime import datetime
from urllib.parse import quote

from gevent.pool import Pool

from modules import go2rtc, query, rtsp_probe

SENSOR_TYPE = 'Tapo'
TAPO_SETTING = 'TapoCloudPassword'
RESYNC_SECONDS = 30
RETRY_SECONDS = 5

registry = go2rtc.StreamRegistry()
_sync_lock = threading.Lock()
_wake = threading.Event()

_HOST = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,252})$')
# no quotes or control characters: the account goes into RTSP headers
_ACCOUNT = re.compile(r'^[^"\x00-\x1f\x7f]{1,128}$')
_offline_since = {}  # CameraID -> ISO time it was first seen offline

PROBE_MESSAGES = {
    'ok': 'Připojení ke kameře funguje.',
    'auth': 'Kamera odmítla účet kamery (špatné jméno nebo heslo).',
    'unreachable': 'Kamera není dostupná (zkontrolujte adresu a zda je zapnutá).',
    'error': 'Kamera neodpověděla jako kamera Tapo (RTSP).',
}


class CameraError(Exception):
    """Invalid input; the message is shown to the user."""


# ---------------- encryption (same key as the Tuya credentials) ----------------

def _cipher():
    from cryptography.fernet import Fernet
    return Fernet(os.environ['FERNET_KEY'])


def encrypt(text):
    return _cipher().encrypt(text.encode('utf-8')).decode('ascii')


def decrypt(token):
    return _cipher().decrypt(token.encode('ascii')).decode('utf-8')


# ---------------- streams ----------------

def stream_id(cameraID):
    return 'cam%d' % int(cameraID)


def rtsp_url(host, user, password):
    return 'rtsp://%s:%s@%s:%d/%s' % (quote(user, safe=''), quote(password, safe=''), host,
                                      rtsp_probe.RTSP_PORT, rtsp_probe.STREAM_PATH)


def wanted_streams():
    return {c['StreamID'] or stream_id(c['CameraID']): rtsp_url(c['Host'], decrypt(c['Username']), decrypt(c['Password']))
            for c in query.get_Cameras()}


def sync_streams():
    """Register every camera in go2rtc and drop the rest. Raises Go2rtcError."""
    with _sync_lock:
        registry.sync(wanted_streams())


def restart_streams():
    """Close every open stream (log out everywhere, user deleted).

    go2rtc restarts empty; the stream loop registers the cameras again.
    """
    try:
        with _sync_lock:
            registry.restart()
    except go2rtc.Go2rtcError as err:
        print(f'go2rtc restart failed: {err}')
    _wake.set()


def stream_loop():
    """Background thread: keeps go2rtc in step with the DB.

    Runs at start and every RESYNC_SECONDS, so streams come back after go2rtc
    (or the Pi) restarts on its own, and soon after restart_streams().
    """
    while True:
        try:
            sync_streams()
            delay = RESYNC_SECONDS
        except Exception as err:  # go2rtc down, DB error: try again soon
            print(f'Camera streams not synced: {err}')
            delay = RETRY_SECONDS
        _wake.wait(delay)
        if _wake.is_set():
            _wake.clear()
            time.sleep(1)  # give a restarting go2rtc a moment


# ---------------- Setting ----------------

def _clean(data, existing=None):
    name = str(data.get('Name') or '').strip()
    host = str(data.get('Host') or '').strip()
    user = str(data.get('User') or '').strip()
    password = str(data.get('Password') or '')
    if not name or len(name) > 50:
        raise CameraError('Zadejte název kamery (nejvýše 50 znaků).')
    if not _HOST.match(host):
        raise CameraError('Zadejte adresu kamery bez http:// a portu, např. 192.168.0.50.')
    if not _ACCOUNT.match(user):
        raise CameraError('Zadejte jméno účtu kamery (bez uvozovek).')
    if not password and existing is None:
        raise CameraError('Zadejte heslo účtu kamery.')
    if password and not _ACCOUNT.match(password):
        raise CameraError('Heslo účtu kamery nesmí obsahovat uvozovky.')
    try:
        areaIDs = sorted({int(a) for a in data.get('AreaIDs') or []})
    except (TypeError, ValueError):
        raise CameraError('Neplatná zóna.')
    if not password:
        password = decrypt(existing['Password'])
    return name, host, user, password, areaIDs


def _sensor_name(name):
    return f'{name} – pohyb'


def get_camera(cameraID):
    """The camera row; raises CameraError when there is none."""
    try:
        camera = query.get_Camera(int(cameraID))
    except (TypeError, ValueError):
        camera = None
    if camera is None:
        raise CameraError('Kamera neexistuje.')
    return camera


def add_camera(data):
    name, host, user, password, areaIDs = _clean(data)
    sensorID = query.insert_virtual_Sensor(_sensor_name(name), SENSOR_TYPE)
    try:
        cameraID = query.insert_Camera(name, host, encrypt(user), encrypt(password), sensorID)
    except Exception:
        query.delete_Sensor(sensorID)  # no orphan motion sensor
        raise
    query.set_Sensor_Areas(sensorID, areaIDs)
    return cameraID


def update_camera(data):
    camera = get_camera(data.get('CameraID'))
    name, host, user, password, areaIDs = _clean(data, camera)
    query.update_Camera(camera['CameraID'], name, host, encrypt(user), encrypt(password))
    query.update_Sensor_Name(camera['SensorID'], _sensor_name(name))
    query.set_Sensor_Areas(camera['SensorID'], areaIDs)


def delete_camera(cameraID):
    camera = get_camera(cameraID)
    query.set_Sensor_Areas(camera['SensorID'], [])
    query.delete_Camera(camera['CameraID'])
    query.delete_Sensor(camera['SensorID'])


def is_camera_sensor(sensorID):
    try:
        return query.get_sensor_type_by_id(int(sensorID)) == SENSOR_TYPE
    except (TypeError, ValueError):
        return False


def test_connection(data):
    """Connection test from Setting; a saved camera may leave the password empty."""
    existing = get_camera(data['CameraID']) if data.get('CameraID') else None
    _, host, user, password, _ = _clean(dict(data, Name=data.get('Name') or 'test'), existing)
    result = rtsp_probe.probe(host, user, password)
    return {'result': result, 'ok': result == 'ok', 'msg': PROBE_MESSAGES[result]}


def _user_or_empty(token):
    try:
        return decrypt(token)
    except Exception:  # FERNET_KEY changed: show empty, the user re-enters it
        return ''


def setting_list():
    result = []
    for c in query.get_Cameras():
        result.append({'CameraID': c['CameraID'], 'Name': c['Name'], 'Host': c['Host'],
                       'User': _user_or_empty(c['Username']), 'StreamID': c['StreamID'],
                       'SensorID': c['SensorID'], 'AreaIDs': query.get_AreaIDs_by_sensorID(c['SensorID'])})
    return result


def set_tapo_password(password):
    if not password:
        raise CameraError('Zadejte heslo k účtu TP-Link (Tapo).')
    query.set_Setting(TAPO_SETTING, encrypt(password))


def tapo_password_set():
    rows = query.get_Setting(TAPO_SETTING)
    return bool(rows and rows[0]['Value'])


# ---------------- Dashboard ----------------

def dashboard_list():
    """Cameras for the carousel; online = RTSP port answers (checked in parallel).

    offlineSince: when this process first saw the camera offline (ISO time).
    lastMotion: the last motion the camera reported (ISO time, issue #17).
    """
    cams = query.get_Cameras()
    online = Pool(8).map(lambda c: rtsp_probe.is_reachable(c['Host']), cams) if cams else []
    result = []
    for c, up in zip(cams, online):
        if up:
            _offline_since.pop(c['CameraID'], None)
        else:
            _offline_since.setdefault(c['CameraID'], datetime.now().isoformat(timespec='seconds'))
        result.append({'CameraID': c['CameraID'], 'Name': c['Name'],
                       'StreamID': c['StreamID'] or stream_id(c['CameraID']), 'online': bool(up),
                       'offlineSince': _offline_since.get(c['CameraID']),
                       'lastMotion': c['LastMotion'].isoformat(timespec='seconds') if c.get('LastMotion') else None})
    return result
