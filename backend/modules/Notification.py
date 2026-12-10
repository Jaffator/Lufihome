"""Web Push notifications to every device of every user who wants them (issue #18, decided in #10).

Two kinds: ALERT (alarm, camera offline / back online, arming failed) goes to
users with Users.NotifyAlert on; INFO (armed / disarmed, camera switched by
hand) to users with NotifyInfo on. A user's devices are their rows in
PushSubscriptions (one per browser that allowed notifications).

The texts are short, in Czech, and never name who did it (that is in the log
only). An alarm opens its detail (/events?alarm=<id>) and is sent with
Urgency high; everything else opens the Dashboard. The tag replaces an earlier
notification of the same kind instead of piling them up.

Sending never blocks or raises in the caller: it runs in one delivery thread
(a real OS thread, see _start). A
device the push service no longer knows (404 / 410) is deleted; a busy push
service (429 / 5xx, or no answer) gets one more try, then the failure is only
printed. VAPID keys come from the environment (.env.example).
"""
import _thread
import json
import os
import queue
import threading
import time
from datetime import datetime

from pywebpush import WebPushException, webpush

from modules import query

ALERT = 'alert'
INFO = 'info'
TTL_SECONDS = 3600
TIMEOUT_SECONDS = 10
RETRY_SECONDS = 2
GONE = (404, 410)
GUARDED = ('secured', 'alert')  # as camera_alarm: a zone in alert is still armed


def _hhmm(when):
    return (when or datetime.now()).strftime('%H:%M')


# ---------------- the events ----------------

def alarm(eventID, areaName, sensorName, cameraName=None, when=None):
    """Alarm in a zone; cameraName when a camera's motion raised it."""
    body = f'Pohyb na kameře {cameraName}' if cameraName else sensorName
    send(ALERT, {'title': f'🚨 Poplach – {areaName}', 'body': f'{body} · {_hhmm(when)}',
                 'url': f'/events?alarm={eventID}', 'tag': f'alarm-{areaName}'}, urgency='high')


def camera_offline(cameraName, since):
    send(ALERT, {'title': f'⚠️ Kamera {cameraName} offline', 'body': f'od {_hhmm(since)}',
                 'url': '/', 'tag': f'camera-{cameraName}'})


def camera_online(cameraName, since=None):
    send(ALERT, {'title': f'✅ Kamera {cameraName} zase online', 'body': f'od {_hhmm(since)}',
                 'url': '/', 'tag': f'camera-{cameraName}'})


def arm_failed(reason):
    send(ALERT, {'title': '⚠️ Zastřežení selhalo', 'body': reason, 'url': '/', 'tag': 'arm-failed'})


def camera_guard(cameraName, guard, when=None):
    """A camera switched hlídá / nehlídá by hand."""
    send(INFO, {'title': f"📷 Kamera {cameraName} {'hlídá' if guard else 'nehlídá'}", 'body': _hhmm(when),
                'url': '/', 'tag': f'camera-guard-{cameraName}'})


def zones_changed(before, when=None):
    """Armed / disarmed: call after zones changed, with {AreaID: Status} taken before.

    "Celý dům" when every zone ends up armed (or disarmed), else the zones'
    names. An alarm (secured -> alert) is no change. before None (unknown):
    nothing is sent. Never raises.
    """
    try:
        if before is None:
            return
        after = query.get_Areas()
        armed, disarmed = [], []
        for area in after:
            was, now = before.get(area['AreaID']), area['Status']
            if (was in GUARDED) != (now in GUARDED):
                (armed if now in GUARDED else disarmed).append(area['AreaName'])
        for names, title, guarded in ((armed, '🔒 Zastřeženo', True), (disarmed, '🔓 Odstřeženo', False)):
            if not names:
                continue
            everything = all((a['Status'] in GUARDED) == guarded for a in after)
            label = 'Celý dům' if everything and len(after) > 1 else ', '.join(names)
            # per zone: arming and disarming the same zones replace each other
            send(INFO, {'title': title, 'body': f'{label} · {_hhmm(when)}', 'url': '/', 'tag': f'arming-{label}'})
    except Exception as err:
        print(f'Arming notification not sent: {err!r}')


def send_test(userName):
    """'Poslat testovací notifikaci': to the user's own devices, whatever the switches."""
    payload = {'title': '✅ LufiHome', 'body': 'Testovací notifikace', 'url': '/', 'tag': 'test'}
    try:
        users = [u for u in query.get_allUsers() if u['UserName'] == userName]
    except Exception as err:
        print(f'Test notification not sent: {err!r}')
        return
    _start(_deliver, users, payload, 'normal')


# ---------------- delivery ----------------

SWITCH = {ALERT: 'NotifyAlert', INFO: 'NotifyInfo'}  # Users column per kind


def send(kind, payload, urgency='normal'):
    """Push payload ({title, body, url, tag}) to everyone who wants this kind.

    Returns at once; never raises.
    """
    try:
        users = [u for u in query.get_allUsers() if u.get(SWITCH[kind])]
    except Exception as err:
        print(f"Notification {payload.get('tag')!a} not sent: {err!r}")
        return
    _start(_deliver, users, payload, urgency)


def _original(module, name, default):
    """The stdlib object gevent's monkey patching replaced (or default)."""
    try:
        from gevent import monkey
        return monkey.get_original(module, name)
    except ImportError:
        return default


_jobs = None
_jobs_lock = _original('threading', 'Lock', threading.Lock)()


def _start(fn, *args):
    """Run fn(*args) in the one delivery thread: a real OS thread, not a
    greenlet. Alarms are raised in RPi.GPIO's own C thread, where a greenlet
    (gevent's threading.Thread) is never scheduled, so the push never went."""
    global _jobs
    with _jobs_lock:
        if _jobs is None:
            _jobs = _original('queue', 'SimpleQueue', queue.SimpleQueue)()
            _original('_thread', 'start_new_thread', _thread.start_new_thread)(_work, (_jobs,))
    _jobs.put((fn, args))


def _work(jobs):
    while True:
        fn, args = jobs.get()
        try:
            fn(*args)
        except Exception as err:
            print(f'Web Push: delivery failed: {err!r}')


def _vapid():
    key = os.environ.get('VAPID_PRIVATE_KEY')
    subject = os.environ.get('VAPID_SUBJECT')
    return (key, subject) if key and subject else None


def _deliver(users, payload, urgency):
    vapid = _vapid()
    if vapid is None:
        print('Web Push: VAPID_PRIVATE_KEY / VAPID_SUBJECT not set, notification not sent')
        return
    data = json.dumps(payload)
    for user in users:
        try:
            devices = query.get_PushSubscriptions_by_user(user['UserID'])
        except Exception as err:
            print(f"Web Push: devices of {user['UserName']} not read: {err!r}")
            continue
        for device in devices:
            _push(device, data, urgency, vapid, user['UserName'])


def _push(device, data, urgency, vapid, userName):
    endpoint = device['Endpoint']
    info = {'endpoint': endpoint, 'keys': {'p256dh': device['P256dh'], 'auth': device['Auth']}}
    for attempt in (1, 2):
        try:
            webpush(info, data, vapid_private_key=vapid[0], vapid_claims={'sub': vapid[1]},
                    ttl=TTL_SECONDS, timeout=TIMEOUT_SECONDS, headers={'Urgency': urgency})
        except WebPushException as err:
            status = getattr(err.response, 'status_code', None)
            if status in GONE:
                print(f'Web Push: device of {userName} is gone ({status}), removed')
                _quietly(query.delete_PushSubscription_by_endpoint, endpoint)
                return
            retry = status is None or status == 429 or status >= 500
        except Exception as err:  # no answer, connection refused
            status, retry = repr(err), True
        else:
            _quietly(query.set_PushSubscription_success, endpoint, datetime.now())
            return
        if not retry or attempt == 2:
            print(f'Web Push: not delivered to a device of {userName} ({status})')
            return
        time.sleep(RETRY_SECONDS)


def _quietly(fn, *args):
    try:
        fn(*args)
    except Exception as err:
        print(f'Web Push: DB not updated: {err!r}')
