"""Camera alarm driven by zones and the manual switch (issue #16, decided in #8).

A camera guards ("hlídá") when one of its zones is secured (or in alert), so
after the exit delay, like every other sensor. Guarding = motion and person
detection on plus the camera's own alarm (siren on detection, the longest
duration the camera offers, else its own setting). Not guarding = the alarm off
first (which ends its siren), then detection off; see deploy/tapo-bridge.

The manual switch (Cameras.ManualOverride: NULL = the zone decides, 1 = on,
0 = off) wins until one of the camera's zones is secured or unsecured. An
alert does not reset it. Any logged-in user may use it; it is logged.

The cameras are driven through the Tapo bridge, a small container with recent
pytapo (issue #23: the TPAP login needs a newer Python than the Pi's). pytapo
is unofficial and the camera or the bridge may be down, so nothing here may take
LufiHome down: the zone hooks only wake the worker, and the worker catches
every error and retries. A refused login is retried only after
AUTH_RETRY_SECONDS (or at once when the host or password changes): Tapo
cameras suspend logins after a few refusals, and a retry every minute would
keep the camera suspended. All bridge calls run one at a time in one native
thread, bounded by CALL_TIMEOUT, so a slow camera never blocks the gevent loop.
"""
import json
import os
import socket
import threading
import time
import urllib.error
import urllib.request

from modules import Notification, cameras, event_log, query

GUARDED = event_log.GUARDED  # a zone in alert is still armed
RESYNC_SECONDS = 60
CALL_TIMEOUT = 60
AUTH_RETRY_SECONDS = 30 * 60
BRIDGE_URL = os.environ.get('TAPO_BRIDGE_URL', 'http://127.0.0.1:8765')
BRIDGE_TIMEOUT = CALL_TIMEOUT - 5  # answer before _run gives up

_wake = threading.Event()
_lock = threading.Lock()
_applied = {}  # CameraID -> (guard, host, cloud password) last set on the camera
_failed = set()  # CameraIDs whose last attempt failed
_arm_failure_sent = set()  # CameraIDs whose failure to guard was notified (#18)
_raised = {}  # CameraID -> AreaID whose alarm this camera's motion raised (red frame)
_controllers = {}  # CameraID -> ((host, cloud password), controller)
_auth_refused = {}  # CameraID -> ((host, cloud password), monotonic time of the refusal)
_pool = None


# ---------------- what the camera should do ----------------

def area_statuses():
    return {a['AreaID']: a['Status'] for a in query.get_Areas()}


def wants_guard(camera, statuses):
    if camera.get('ManualOverride') is not None:
        return bool(camera['ManualOverride'])
    return any(statuses.get(a) in GUARDED for a in query.get_AreaIDs_by_sensorID(camera['SensorID']))


def with_guard_state(dashboard):
    """Add guarding / manual / guardFailed / alarm to the Dashboard camera list.

    alarm: this camera's motion raised the alarm of a zone still in alert
    (the frame blinks red until the zone is disarmed).
    """
    statuses = area_statuses()
    rows = {c['CameraID']: c for c in query.get_Cameras()}
    for cid, areaID in list(_raised.items()):
        if statuses.get(areaID) != 'alert':
            _raised.pop(cid, None)  # disarmed since
    for item in dashboard:
        camera = rows.get(item['CameraID'])
        item['guarding'] = bool(camera and wants_guard(camera, statuses))
        item['manual'] = bool(camera and camera.get('ManualOverride') is not None)
        item['guardFailed'] = item['CameraID'] in _failed
        item['alarm'] = item['CameraID'] in _raised
    return dashboard


def raised_alarm(cameraID, areaID):
    """This camera's motion raised the alarm of areaID (camera_motion)."""
    _raised[cameraID] = areaID


# ---------------- changes ----------------

def zones_changed(before):
    """Call after zones changed status; before = area_statuses() taken earlier.

    Securing or unsecuring a zone resets the manual switch of its cameras.
    before=None (snapshot failed): keep every switch, only resync.
    Never raises: arming must not fail because of a camera.
    """
    try:
        after = area_statuses() if before is not None else {}
        flipped = {a for a in after if (before.get(a) in GUARDED) != (after[a] in GUARDED)}
        for cid, areaID in list(_raised.items()):
            if after.get(areaID) != 'alert':
                _raised.pop(cid, None)  # alarm over: frame no longer red
        if flipped:
            for camera in query.get_Cameras():
                if camera.get('ManualOverride') is None:
                    continue
                if flipped & set(query.get_AreaIDs_by_sensorID(camera['SensorID'])):
                    query.set_Camera_ManualOverride(camera['CameraID'], None)
        request_sync()
        _broadcast()
    except Exception as err:
        print(f'Camera alarm not updated after zone change: {err}')


def set_manual(cameraID, guard, userName):
    """Manual switch hlídá / nehlídá. Raises cameras.CameraError on bad input."""
    if not isinstance(guard, bool):
        raise cameras.CameraError('Neplatný stav přepínače.')
    camera = cameras.get_camera(cameraID)
    query.set_Camera_ManualOverride(camera['CameraID'], 1 if guard else 0)
    event_log.record(event_log.CAMERA_GUARD, sensorName=camera['Name'], cameraID=camera['CameraID'],
                     userName=userName, detail='on' if guard else 'off')
    print(f"Camera {camera['Name']}: guarding switched {'on' if guard else 'off'} by {userName}")
    Notification.camera_guard(camera['Name'], guard)
    request_sync()
    _broadcast()


def request_sync():
    """Wake the worker: apply the wanted state to the cameras soon."""
    _wake.set()


def _broadcast():
    from web import SocketIO_events
    SocketIO_events.broadcast_cameras()


# ---------------- applying it to the cameras ----------------

def reset():
    """Forget what was applied (tests, or after the Tapo password changed)."""
    _applied.clear()
    _failed.clear()
    _arm_failure_sent.clear()
    _raised.clear()
    _controllers.clear()
    _auth_refused.clear()


def is_auth_error(err):
    """The bridge's LoginRefused, or pytapo's 'Invalid authentication data' / 'Temporary Suspension'."""
    if isinstance(err, LoginRefused):
        return True
    text = str(err).lower()
    return 'authentication' in text or 'suspension' in text


def _cloud_password():
    rows = query.get_Setting(cameras.TAPO_SETTING)
    if not rows or not rows[0]['Value']:
        return None
    return cameras.decrypt(rows[0]['Value'])


def _controller(camera, password):
    key = (camera['Host'], password)
    cached = _controllers.get(camera['CameraID'])
    if cached and cached[0] == key:
        return cached[1]
    controller = make_controller(camera['Host'], password)
    _controllers[camera['CameraID']] = (key, controller)
    return controller


def reconcile():
    """Bring every camera to the state its zones (or the switch) want.

    Only cameras whose wanted state changed since the last success are sent;
    failures are remembered and tried again on the next round.
    """
    with _lock:
        try:
            cams = query.get_Cameras()
            statuses = area_statuses()
            password = _cloud_password()
        except Exception as err:
            print(f'Camera alarm: cannot read the DB: {err}')
            return
        known = {c['CameraID'] for c in cams}
        for cid in list(_applied):
            if cid not in known:
                _applied.pop(cid, None)
                _controllers.pop(cid, None)
                _auth_refused.pop(cid, None)
        _failed.intersection_update(known)
        _arm_failure_sent.intersection_update(known)
        for camera in cams:
            cid = camera['CameraID']
            guard = wants_guard(camera, statuses)
            if not guard:
                _arm_failure_sent.discard(cid)  # the next arming may be reported again
            if password is None:
                _fail(camera, guard, 'není zadané heslo k účtu Tapo')  # set in Setting
                continue
            target = (guard, camera['Host'], password)
            if _applied.get(cid) == target:
                continue
            login = (camera['Host'], password)
            refused = _auth_refused.get(cid)
            if refused and refused[0] == login and time.monotonic() - refused[1] < AUTH_RETRY_SECONDS:
                _fail(camera, guard, 'kamera odmítla přihlášení')
                continue
            try:
                controller = _controller(camera, password)
                _run(controller.arm if guard else controller.disarm)
            except Exception as err:
                print(f"Camera {camera['Name']}: alarm not {'armed' if guard else 'disarmed'}: {err!r}")
                if is_auth_error(err):
                    _auth_refused[cid] = (login, time.monotonic())
                    print(f"Camera {camera['Name']}: login refused, next try in {AUTH_RETRY_SECONDS // 60} min"
                          " or after the TP-Link password changes")
                _applied.pop(cid, None)
                _controllers.pop(cid, None)  # log in again next time
                _fail(camera, guard, 'kamera nebo Tapo bridge neodpovídá'
                      if not is_auth_error(err) else 'kamera odmítla přihlášení')
                continue
            _applied[cid] = target
            _failed.discard(cid)
            _arm_failure_sent.discard(cid)
            _auth_refused.pop(cid, None)


def _fail(camera, guard, reason):
    """Remember the failure; a camera whose zone is armed but which cannot
    guard is an arming failure, sent once until the camera works again. A
    camera switched on by hand only shows guardFailed: nothing was armed."""
    cid = camera['CameraID']
    if guard and camera.get('ManualOverride') is None and cid not in _arm_failure_sent:
        _arm_failure_sent.add(cid)
        text = f"Alarm kamery {camera['Name']} se nepodařilo zapnout: {reason}."
        event_log.record(event_log.ARM_FAILED, sensorName=camera['Name'], cameraID=cid, detail=text)
        Notification.arm_failed(text)
    _failed.add(cid)


def alarm_loop():
    """Background thread: apply changes as they come, retry every RESYNC_SECONDS."""
    while True:
        try:
            reconcile()
        except BaseException as err:  # never let the thread die (gevent.Timeout too)
            print(f'Camera alarm loop error: {err!r}')
        _wake.wait(RESYNC_SECONDS)
        _wake.clear()


def _run(fn):
    """Run fn in the one native camera thread; the calling greenlet waits."""
    global _pool
    if _pool is None:
        from gevent.threadpool import ThreadPool
        _pool = ThreadPool(1)
    from gevent import Timeout
    try:
        return _pool.spawn(fn).get(timeout=CALL_TIMEOUT)
    except Timeout:  # a BaseException: would kill the worker if let through
        raise TimeoutError(f'camera did not answer in {CALL_TIMEOUT} s')


# ---------------- the Tapo bridge ----------------

class BridgeError(Exception):
    """The Tapo bridge or the camera behind it failed."""


class LoginRefused(BridgeError):
    """The camera refused the TP-Link password or suspended logins."""


class BridgeController:
    """Asks the Tapo bridge (deploy/tapo-bridge) to arm or disarm one camera.

    The bridge runs recent pytapo, which can do the cameras' TPAP login, in its
    own container; it keeps the camera session between calls.
    """

    def __init__(self, host, cloud_password):
        self.host = host
        self.cloud_password = cloud_password

    def arm(self):
        self._call('arm')

    def disarm(self):
        self._call('disarm')

    def _call(self, action):
        body = json.dumps({'host': self.host, 'password': self.cloud_password}).encode()
        request = urllib.request.Request(f'{BRIDGE_URL}/{action}', data=body, method='POST',
                                         headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=BRIDGE_TIMEOUT) as response:
                response.read()
        except urllib.error.HTTPError as err:
            try:
                reply = json.loads(err.read() or b'{}')
            except (ValueError, OSError):
                reply = {}
            error = LoginRefused if reply.get('auth') else BridgeError
            raise error(f"Tapo bridge: {reply.get('error') or err}") from err
        except socket.timeout as err:
            raise TimeoutError(f'Tapo bridge did not answer in {BRIDGE_TIMEOUT} s') from err
        except (urllib.error.URLError, OSError) as err:
            raise ConnectionError(f'Tapo bridge not reachable at {BRIDGE_URL}: {err}') from err


def make_controller(host, cloud_password):
    return BridgeController(host, cloud_password)
