"""Camera motion as a LufiHome alarm, and camera offline warnings (issue #17, decided in #8).

Every camera has one watcher thread (a greenlet under gevent) holding an
ONVIF pull-point subscription (modules/onvif_events) on the camera account.
The camera only sends motion while its own detection is on, which
camera_alarm turns on when the camera guards. Any motion (IsMotion or
IsPeople) goes the way of every other sensor, through the camera's virtual
motion sensor: siren, notification and the alarm log, but only in a zone
that is secured and only when the camera is not switched off by hand. A zone
already in alert is not alerted again, like the GPIO sensors. A camera
switched on by hand in an unsecured zone sounds only its own siren: no
LufiHome alarm there (#17, confirmed by the owner over #8's wording).
Motion still going on when a subscription starts (ONVIF "Initialized")
counts as motion: it is real.

A lost subscription (camera rebooted, Wi-Fi down) is created again, after a
delay that grows up to MAX_RETRY_SECONDS; a refused camera account is tried
again after AUTH_RETRY_SECONDS.

A camera whose RTSP port has not answered for OFFLINE_SECONDS is a warning,
not an alarm (#8): always in the camera log, and a notification to everyone
when the camera guards. Coming back is logged too, and sent when "offline" was.
The supervisor loop checks that every CHECK_SECONDS and keeps one watcher per
camera.
"""
import threading
import time
from datetime import datetime, timedelta

from modules import LoopAlarmEvent, Notification, camera_alarm, cameras, event_log, onvif_events, query, rtsp_probe

CHECK_SECONDS = 30
OFFLINE_SECONDS = 120
MOTION_REFRESH_SECONDS = 10  # "poslední pohyb": DB write and broadcast at most this often
RENEW_SECONDS = onvif_events.TERMINATION_SECONDS // 2
FIRST_RETRY_SECONDS = 5
MAX_RETRY_SECONDS = 60
AUTH_RETRY_SECONDS = 5 * 60

_watchers = {}  # CameraID -> (login, Watcher)
_down_since = {}  # CameraID -> monotonic time the camera was first seen unreachable
_reported_offline = {}  # CameraID -> whether "offline" was also sent as a notification
_last_written = {}  # CameraID -> monotonic time LastMotion was last written
_lock = threading.Lock()


def reset():
    """Stop every watcher and forget all state (tests)."""
    for _, watcher in list(_watchers.values()):
        watcher.stop()
    _watchers.clear()
    _down_since.clear()
    _reported_offline.clear()
    _last_written.clear()


# ---------------- motion ----------------

def alarm_area(camera):
    """The zone motion of this camera alerts, or None (unsecured, or switched off by hand)."""
    if camera.get('ManualOverride') == 0:
        return None
    statuses = camera_alarm.area_statuses()
    for areaID in query.get_AreaIDs_by_sensorID(camera['SensorID']):
        if statuses.get(areaID) == 'secured':
            return areaID
    return None


def motion(cameraID):
    """The camera saw motion. Never raises: it runs in the watcher thread."""
    try:
        camera = query.get_Camera(cameraID)
        if camera is None:
            return  # deleted meanwhile
        with _lock:
            areaID = alarm_area(camera)
            if areaID is not None:
                print(f"Camera {camera['Name']}: motion in a secured zone, alarm")
                camera_alarm.raised_alarm(cameraID, areaID)  # red frame on the Dashboard
                LoopAlarmEvent.alert(camera['SensorID'], areaID)
                _broadcast()
        now = time.monotonic()
        last = _last_written.get(cameraID)
        if last is None or now - last >= MOTION_REFRESH_SECONDS:
            _last_written[cameraID] = now
            query.set_Camera_LastMotion(cameraID, datetime.now())
            _broadcast()
    except Exception as err:
        print(f'Camera {cameraID}: motion not handled: {err!r}')


def _broadcast():
    from web import SocketIO_events
    SocketIO_events.broadcast_cameras()


# ---------------- one camera's subscription ----------------

class Watcher:
    """Keeps one ONVIF pull point open on one camera and passes motion on.

    step() does one thing (subscribe, or one long pull) and returns how long to
    wait before the next one; run() loops it until stop().
    """

    def __init__(self, cameraID, name, make_pullpoint, on_motion, clock=time.monotonic):
        self.cameraID = cameraID
        self.name = name
        self.make_pullpoint = make_pullpoint
        self.on_motion = on_motion
        self.clock = clock
        self.pullpoint = None
        self.renewed = None
        self.retry = 0
        self.error = None  # last error text, printed once
        self.stopped = threading.Event()

    def step(self):
        if self.stopped.is_set():
            self._unsubscribe()
            return None
        try:
            if self.pullpoint is None:
                pullpoint = self.make_pullpoint()
                pullpoint.subscribe()
                self.pullpoint = pullpoint
                self.renewed = self.clock()
                if self.error:
                    print(f'Camera {self.name}: motion events back')
                self.error = None
                return 0
            if self.clock() - self.renewed >= RENEW_SECONDS:
                self.pullpoint.renew()
                self.renewed = self.clock()
            notifications = self.pullpoint.pull()
            self.retry = 0
            if onvif_events.has_motion(notifications) and not self.stopped.is_set():
                self.on_motion(self.cameraID)
            return 0
        except Exception as err:
            return self._failed(err)

    def _unsubscribe(self):
        if self.pullpoint is not None:
            self.pullpoint.unsubscribe()
            self.pullpoint = None

    def _failed(self, err):
        self._unsubscribe()
        if isinstance(err, onvif_events.OnvifAuthError):
            delay = AUTH_RETRY_SECONDS
        else:
            delay = min(MAX_RETRY_SECONDS, FIRST_RETRY_SECONDS * 2 ** self.retry)
            self.retry += 1
        text = f'{type(err).__name__}: {err}'
        if text != self.error:
            print(f'Camera {self.name}: no motion events ({text}), retrying')
            self.error = text
        return delay

    def run(self):
        while not self.stopped.is_set():
            try:
                delay = self.step()
            except BaseException as err:  # never die (gevent.Timeout too)
                print(f'Camera {self.name}: watcher error: {err!r}')
                delay = MAX_RETRY_SECONDS
            if delay:
                self.stopped.wait(delay)
        self._unsubscribe()

    def start(self):
        thread = threading.Thread(target=self.run, name=f'camera-motion-{self.cameraID}')
        thread.daemon = True
        thread.start()

    def stop(self):
        """Ask the watcher to end. Its own thread unsubscribes once a pull under
        way returns (at most PULL_SECONDS): the PullPoint has one user only."""
        self.stopped.set()


# ---------------- all cameras ----------------

def _login(camera):
    return (camera['Host'], cameras.decrypt(camera['Username']), cameras.decrypt(camera['Password']))


def supervise():
    """One watcher per camera; a new host or camera account restarts it."""
    cams = query.get_Cameras()
    known = {c['CameraID'] for c in cams}
    for cid in [c for c in _watchers if c not in known]:
        _watchers.pop(cid)[1].stop()
    for camera in cams:
        cid = camera['CameraID']
        try:
            login = _login(camera)
        except Exception as err:  # FERNET_KEY changed: the account must be entered again
            print(f"Camera {camera['Name']}: camera account unreadable: {err!r}")
            continue
        current = _watchers.get(cid)
        if current and current[0] == login:
            continue
        if current:
            current[1].stop()
        host, user, password = login
        watcher = Watcher(cid, camera['Name'],
                          lambda h=host, u=user, p=password: onvif_events.PullPoint(h, u, p), motion)
        _watchers[cid] = (login, watcher)
        watcher.start()


def check_online():
    """Offline for OFFLINE_SECONDS = warning; back online after that = logged too. Never raises."""
    try:
        cams = query.get_Cameras()
    except Exception as err:
        print(f'Camera online check: cannot read the DB: {err!r}')
        return
    known = {c['CameraID'] for c in cams}
    for state in (_down_since, _reported_offline):
        for cid in [c for c in state if c not in known]:
            state.pop(cid)
    try:
        statuses = camera_alarm.area_statuses()
    except Exception as err:
        print(f'Camera online check: cannot read the zones: {err!r}')
        statuses = {}
    now = time.monotonic()
    for camera in cams:
        cid = camera['CameraID']
        try:
            up = rtsp_probe.is_reachable(camera['Host'])
        except Exception:
            up = False
        if up:
            _down_since.pop(cid, None)
            if cid in _reported_offline:
                notify = _reported_offline.pop(cid)
                _report(camera, 'online', lambda: Notification.camera_online(camera['Name'], datetime.now()), notify)
            continue
        since = _down_since.setdefault(cid, now)
        if now - since >= OFFLINE_SECONDS and cid not in _reported_offline:
            notify = camera_alarm.wants_guard(camera, statuses)
            _reported_offline[cid] = notify
            went_down = datetime.now() - timedelta(seconds=now - since)
            _report(camera, 'offline', lambda: Notification.camera_offline(camera['Name'], went_down), notify)


def _report(camera, action, send, notify):
    print(f"Camera {camera['Name']}: {action}")
    kind = event_log.CAMERA_ONLINE if action == 'online' else event_log.CAMERA_OFFLINE
    steps = [lambda: event_log.record(kind, sensorName=camera['Name'], cameraID=camera['CameraID']), _broadcast]
    if notify:
        steps.insert(1, send)
    for step in steps:
        try:
            step()
        except Exception as err:
            print(f"Camera {camera['Name']}: {action} not fully reported: {err!r}")


def motion_loop():
    """Background thread: watchers for every camera, and the offline check."""
    while True:
        for job in (supervise, check_online):
            try:
                job()
            except BaseException as err:  # never let the thread die (gevent.Timeout too)
                print(f'Camera motion: {job.__name__} failed: {err!r}')
        time.sleep(CHECK_SECONDS)
