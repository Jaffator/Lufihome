"""Camera snapshots of an alarm (issue #19, decided in #10).

An alarm in a zone with cameras takes a series of 3 snapshots (at 0, +3 and
+8 s) from every camera of the zone that is online, whatever its manual
switch. The alarm's notification goes with the first snapshot (a signed link,
shown by Android). Another alarm in the zone while its series runs starts no
new series.

Files: JPEG in SNAPSHOT_DIR as YYYY/MM/<AlarmEventLogId>_<CameraId>_<1-3>.jpg,
rows in AlarmSnapshots (UUID ids); a snapshot that could not be taken is a
row without Path, so the alarm's detail can say so. Kept
Setting.SnapshotRetentionDays days (default 90, 0 = forever); with less than
1 GB free the oldest go first and the admins are told.

Only logged-in users get a file (web/events), or anyone with a link signed
for that one snapshot (HMAC with SNAPSHOT_SECRET), valid 2 hours.
"""
import base64
import hashlib
import hmac
import os
import shutil
import time
import uuid
from datetime import datetime, timedelta
from urllib import request
from urllib.parse import urlencode

from modules import Notification, cameras, event_log, native_thread, query, rtsp_probe

SERIES_SECONDS = (0, 3, 8)
LINK_SECONDS = 2 * 3600
DEFAULT_RETENTION_DAYS = 90
MIN_FREE_BYTES = 2 ** 30
BATCH = 100  # snapshots deleted at a time when the disk is nearly full
FRAME_TIMEOUT_SECONDS = 8  # go2rtc opens the camera's stream first
CLEANUP_SECONDS = 24 * 3600
GO2RTC_URL = 'http://127.0.0.1:1984'

_running = set()  # AreaIDs whose series is being taken
_lock = native_thread.Lock()


def reset():
    """Forget running series (tests)."""
    _running.clear()


def snapshot_dir():
    return os.environ.get('SNAPSHOT_DIR') or os.path.join(os.path.expanduser('~'), 'lufihome_snapshots')


# ---------------- seams (stubbed in tests) ----------------

def _spawn(fn, *args):
    # a real OS thread: alarms come from RPi.GPIO's C thread (native_thread)
    native_thread.start(fn, *args)


def _sleep(seconds):
    native_thread.sleep(seconds)


def _now():
    return datetime.now()


def _fetch_frame(streamID):
    """One JPEG from the camera's go2rtc stream."""
    url = f'{GO2RTC_URL}/api/frame.jpeg?' + urlencode({'src': streamID})
    with request.urlopen(url, timeout=FRAME_TIMEOUT_SECONDS) as resp:
        data = resp.read()
    if not data.startswith(b'\xff\xd8'):
        raise OSError('go2rtc did not return a JPEG')
    return data


def _is_online(camera):
    return rtsp_probe.is_reachable(camera['Host'])


def _free_bytes(path):
    return shutil.disk_usage(path).free


# ---------------- the series ----------------

def capture_alarm(eventID, areaID, notify):
    """Take the alarm's snapshots; notify(link or None) exactly once.

    notify gets the signed link of the first snapshot as soon as it is taken,
    or None at once when there is nothing to take. Never raises.
    """
    try:
        cams = [c for c in query.get_Cameras() if areaID in query.get_AreaIDs_by_sensorID(c['SensorID'])]
    except Exception as err:
        print(f'Snapshots of alarm {eventID}: cannot read the cameras: {err!r}')
        cams = []
    with _lock:
        start = bool(cams) and areaID not in _running
        if start:
            _running.add(areaID)
    if not start:
        _notify(notify, None)
        return
    try:
        _spawn(_series, eventID, areaID, cams, notify)
    except Exception as err:
        print(f'Snapshots of alarm {eventID} not started: {err!r}')
        with _lock:
            _running.discard(areaID)
        _notify(notify, None)


def _series(eventID, areaID, cams, notify):
    notified = False
    try:
        # all cameras at once: the notification waits for the first snapshot
        up = native_thread.run_all([lambda c=c: _online(c) for c in cams])
        online = [c for c, ok in zip(cams, up) if ok]
        if not online:
            return
        start = _now()
        for seq, at in enumerate(SERIES_SECONDS, 1):
            wait = (start + timedelta(seconds=at) - _now()).total_seconds()
            if wait > 0:
                _sleep(wait)
            taken = native_thread.run_all([lambda c=c, n=seq: _take(eventID, c, n) for c in online])
            if seq == 1:
                notified = True
                first = next((sid for sid in taken if sid), None)
                _notify(notify, _link(first) if first else None)
    except Exception as err:
        print(f'Snapshots of alarm {eventID} stopped: {err!r}')
    finally:
        with _lock:
            _running.discard(areaID)
        if not notified:
            _notify(notify, None)


def _online(camera):
    try:
        return _is_online(camera)
    except Exception:
        return False


def _notify(notify, link):
    try:
        notify(link)
    except Exception as err:
        print(f'Alarm notification not sent: {err!r}')


def _link(snapshotID):
    try:
        return signed_url(snapshotID)
    except Exception as err:  # SNAPSHOT_SECRET missing: no picture in the notification
        print(f'Snapshot link not signed: {err!r}')
        return None


def _take(eventID, camera, seq):
    """One snapshot, recorded even when it failed. Its id, or None."""
    cid = camera['CameraID']
    when = _now()
    try:
        path = _store(eventID, cid, seq, when, _fetch_frame(camera.get('StreamID') or cameras.stream_id(cid)))
    except Exception as err:
        print(f"Snapshot {seq} of camera {camera['CameraID']} for alarm {eventID} failed: {err!r}")
        path = None
    snapshotID = str(uuid.uuid4())
    query.insert_AlarmSnapshot(snapshotID, eventID, cid, seq, path, when)
    return snapshotID if path else None


def _store(eventID, cameraID, seq, when, data):
    rel = when.strftime('%Y/%m/') + f'{int(eventID)}_{int(cameraID)}_{int(seq)}.jpg'
    full = os.path.join(snapshot_dir(), rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full + '.part', 'wb') as f:
        f.write(data)
    os.replace(full + '.part', full)
    return rel


# ---------------- access ----------------

def file_path(row):
    """The snapshot's file inside SNAPSHOT_DIR, or None (failed, or a path leading outside)."""
    if not row or not row.get('Path'):
        return None
    base = os.path.realpath(snapshot_dir())
    full = os.path.realpath(os.path.join(base, row['Path']))
    return full if os.path.commonpath([base, full]) == base else None


def _secret():
    secret = os.environ.get('SNAPSHOT_SECRET')
    if not secret:
        raise RuntimeError('SNAPSHOT_SECRET not set')
    return secret.encode()


def _signature(snapshotID, exp):
    mac = hmac.new(_secret(), f'{snapshotID}.{int(exp)}'.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).rstrip(b'=').decode()


def signed_url(snapshotID, now=None):
    """Link to this one snapshot that works without login for LINK_SECONDS."""
    exp = int(((now or _now()) + timedelta(seconds=LINK_SECONDS)).timestamp())
    return f'/api/snapshots/{snapshotID}?exp={exp}&sig={_signature(snapshotID, exp)}'


def verify(snapshotID, exp, sig, now=None):
    """Whether exp/sig is a valid, unexpired link to snapshotID."""
    if not isinstance(exp, str) or not exp.isdigit() or len(exp) > 12 or exp != str(int(exp)):
        return False  # only exp as signed_url wrote it
    if not isinstance(sig, str) or not sig or len(sig) > 64:
        return False
    if int(exp) < (now or _now()).timestamp():
        return False
    try:
        return hmac.compare_digest(_signature(snapshotID, exp), sig)
    except RuntimeError:
        return False


# ---------------- retention ----------------

def retention_days():
    try:
        return max(0, int(query.get_Setting('SnapshotRetentionDays')[0]['Value']))
    except (IndexError, KeyError, TypeError, ValueError):
        return DEFAULT_RETENTION_DAYS


def cleanup(now=None):
    """Delete snapshots past retention, then the oldest while under 1 GB free."""
    now = now or _now()
    days = retention_days()
    if days:
        _delete(query.get_AlarmSnapshots_before(now - timedelta(days=days)))
    base = snapshot_dir()
    freed = 0
    if os.path.isdir(base):
        free = _free_bytes(base)
        while free < MIN_FREE_BYTES:
            oldest = query.get_AlarmSnapshots_oldest(BATCH)
            if not oldest:
                break
            _delete(oldest)
            freed += len(oldest)
            was, free = free, _free_bytes(base)
            if free <= was:
                break  # something else fills the disk: keep the remaining snapshots
    if freed:
        print(f'Snapshots: disk nearly full, {freed} oldest deleted')
        event_log.record(event_log.DISK_LOW, detail=str(freed))
        Notification.disk_low(freed)


def _delete(rows):
    if not rows:
        return
    for row in rows:
        path = file_path(row)
        if path:
            try:
                os.remove(path)
            except OSError:
                pass  # already gone
    query.delete_AlarmSnapshots([row['Id'] for row in rows])


def cleanup_loop():
    """Background thread: the daily cleanup."""
    while True:
        try:
            cleanup()
        except Exception as err:
            print(f'Snapshot cleanup failed: {err!r}')
        time.sleep(CLEANUP_SECONDS)  # started as a greenlet (Main.py): gevent's sleep
