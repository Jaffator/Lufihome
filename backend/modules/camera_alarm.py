"""Camera alarm driven by zones and the manual switch (issue #16, decided in #8).

A camera guards ("hlídá") when one of its zones is secured (or in alert), so
after the exit delay, like every other sensor. Guarding = motion and person
detection on plus the camera's own alarm (siren on detection, longest duration
the camera offers). Not guarding = all of that off and stopManualAlarm().

The manual switch (Cameras.ManualOverride: NULL = the zone decides, 1 = on,
0 = off) wins until one of the camera's zones is secured or unsecured. An
alert does not reset it. Any logged-in user may use it; it is logged.

pytapo is unofficial and the camera may be offline, so nothing here may take
LufiHome down: the zone hooks only wake the worker, and the worker catches
every error and retries. A refused login is retried only after
AUTH_RETRY_SECONDS (or at once when the host or password changes): Tapo
cameras suspend logins after a few refusals, and a retry every minute would
keep the camera suspended. All pytapo calls run one at a time in one native
thread (pytapo runs its own asyncio loop in places, which must stay out of the
gevent loop).
"""
import threading
import time

from modules import cameras, query

GUARDED = ('secured', 'alert')
RESYNC_SECONDS = 60
CALL_TIMEOUT = 60
AUTH_RETRY_SECONDS = 30 * 60
CAMERA_ADMIN = 'admin'  # pytapo logs in as admin with the TP-Link cloud password

_wake = threading.Event()
_lock = threading.Lock()
_applied = {}  # CameraID -> (guard, host, cloud password) last set on the camera
_failed = set()  # CameraIDs whose last attempt failed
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
    """Add guarding / manual / guardFailed to the Dashboard camera list."""
    statuses = area_statuses()
    rows = {c['CameraID']: c for c in query.get_Cameras()}
    for item in dashboard:
        camera = rows.get(item['CameraID'])
        item['guarding'] = bool(camera and wants_guard(camera, statuses))
        item['manual'] = bool(camera and camera.get('ManualOverride') is not None)
        item['guardFailed'] = item['CameraID'] in _failed
    return dashboard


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
    query.insert_CameraLog(camera['CameraID'], userName, 'on' if guard else 'off')
    print(f"Camera {camera['Name']}: guarding switched {'on' if guard else 'off'} by {userName}")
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
    _controllers.clear()
    _auth_refused.clear()


def is_auth_error(err):
    """pytapo's 'Invalid authentication data' / 'Temporary Suspension'."""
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
        for camera in cams:
            cid = camera['CameraID']
            if password is None:
                _failed.add(cid)  # the TP-Link password is not set in Setting
                continue
            guard = wants_guard(camera, statuses)
            target = (guard, camera['Host'], password)
            if _applied.get(cid) == target:
                continue
            login = (camera['Host'], password)
            refused = _auth_refused.get(cid)
            if refused and refused[0] == login and time.monotonic() - refused[1] < AUTH_RETRY_SECONDS:
                _failed.add(cid)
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
                _failed.add(cid)
                continue
            _applied[cid] = target
            _failed.discard(cid)
            _auth_refused.pop(cid, None)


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
    """Run fn in the one native pytapo thread; the calling greenlet waits."""
    global _pool
    if _pool is None:
        from gevent.threadpool import ThreadPool
        _pool = ThreadPool(1)
    from gevent import Timeout
    try:
        return _pool.spawn(fn).get(timeout=CALL_TIMEOUT)
    except Timeout:  # a BaseException: would kill the worker if let through
        raise TimeoutError(f'camera did not answer in {CALL_TIMEOUT} s')


# ---------------- pytapo ----------------

def make_controller(host, cloud_password):
    def connect():
        from pytapo import Tapo  # imported late: a broken pytapo must not stop LufiHome
        return Tapo(host, CAMERA_ADMIN, cloud_password, cloud_password)
    return TapoController(connect)


def max_alarm_duration(config):
    """Longest alarm duration the camera offers, found in getAlarmConfig().

    Looks for a list or {min, max} range under a key containing "duration".
    None when the camera reports only its current value: keep its own setting.
    """
    found = []

    def number(v):
        try:
            return int(v)
        except (TypeError, ValueError):
            return None

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if 'duration' in str(key).lower():
                    if isinstance(value, (list, tuple)):
                        found.extend(n for n in map(number, value) if n is not None)
                    elif isinstance(value, dict) and number(value.get('max')) is not None:
                        found.append(number(value['max']))
                walk(value)
        elif isinstance(node, (list, tuple)):
            for item in node:
                walk(item)

    walk(config)
    return max(found) if found else None


class TapoController:
    """Turns the camera's own alarm on and off through pytapo.

    connect() makes the pytapo.Tapo session on first use (inside the pytapo
    thread); a failed call drops the controller, so the next one logs in again.
    """

    def __init__(self, connect):
        self._connect = connect
        self._tapo = None

    @property
    def tapo(self):
        if self._tapo is None:
            self._tapo = self._connect()
        return self._tapo

    def arm(self):
        tapo = self.tapo
        tapo.setMotionDetection(True)
        tapo.setPersonDetection(True)
        options = {'soundEnabled': True, 'lightEnabled': False}
        duration = max_alarm_duration(tapo.getAlarmConfig())
        if duration is not None:
            options['alarmDuration'] = duration
        tapo.setAlarm(True, **options)

    def disarm(self):
        """Silence the siren first; try every step even if one fails."""
        tapo = self.tapo
        errors = []
        for step in (tapo.stopManualAlarm,
                     lambda: tapo.setAlarm(False, soundEnabled=True, lightEnabled=False),
                     lambda: tapo.setMotionDetection(False),
                     lambda: tapo.setPersonDetection(False)):
            try:
                step()
            except Exception as err:
                if is_auth_error(err):
                    raise  # every further step would log in again
                errors.append(err)
        if errors:
            raise errors[0]
