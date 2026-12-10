"""Web Push notifications (issue #18, decided in #10).

Reuses the in-memory DB of test_cameras_api, where modules.Notification is a
mock for everyone else; here the real module is loaded on its own and its
webpush call is a fake that records what would be sent.
Run from backend/: python -m unittest tests.test_notification
"""
import importlib.util
import json
import os
import unittest
from datetime import datetime
from unittest import mock

from tests.test_cameras_api import BACKEND, DB, _query

os.environ.setdefault('VAPID_PRIVATE_KEY', 'test-private')
os.environ.setdefault('VAPID_PUBLIC_KEY', 'test-public')
os.environ.setdefault('VAPID_SUBJECT', 'mailto:admin@example.com')

_spec = importlib.util.spec_from_file_location('notification_under_test',
                                               os.path.join(BACKEND, 'modules', 'Notification.py'))
Notification = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(Notification)


# ---------------- fake push subscriptions in the in-memory DB ----------------

def _subs():
    return DB.setdefault('subs', [])


def _subs_of(userID):
    return [dict(s) for s in _subs() if s['UserID'] == int(userID)]


def _delete_endpoint(endpoint):
    DB['subs'] = [s for s in _subs() if s['Endpoint'] != endpoint]


def _success(endpoint, when):
    for s in _subs():
        if s['Endpoint'] == endpoint:
            s['LastSuccessAt'] = when


_query.get_allUsers = lambda: [dict(u) for u in DB['users'].values()]
_query.get_PushSubscriptions_by_user = _subs_of
_query.delete_PushSubscription_by_endpoint = _delete_endpoint
_query.set_PushSubscription_success = _success


def add_user(name, userID, admin=False, alert=True, info=False):
    DB['users'][name] = {'UserID': userID, 'UserName': name, 'AccountType': 'admin' if admin else 'user',
                         'Pass': '', 'TokenVersion': 0, 'NotifyAlert': int(alert), 'NotifyInfo': int(info)}


def add_device(userID, endpoint):
    _subs().append({'Id': len(_subs()) + 1, 'UserID': userID, 'Endpoint': endpoint,
                    'P256dh': 'key-' + endpoint, 'Auth': 'auth-' + endpoint, 'DeviceName': 'Telefon',
                    'LastSuccessAt': None})


class FakeResponse:
    def __init__(self, status):
        self.status_code = status
        self.headers = {}
        self.text = ''


class Pusher:
    """Fake pywebpush.webpush: records calls, fails as scripted per endpoint."""

    def __init__(self):
        self.calls = []
        self.fail = {}  # endpoint -> list of status codes to answer with, in turn

    def __call__(self, subscription_info, data, **kwargs):
        endpoint = subscription_info['endpoint']
        self.calls.append((endpoint, json.loads(data), kwargs))
        statuses = self.fail.get(endpoint)
        if statuses:
            status = statuses.pop(0)
            raise Notification.WebPushException('push failed', response=FakeResponse(status))
        return FakeResponse(201)

    def endpoints(self):
        return [c[0] for c in self.calls]

    def payload(self, i=-1):
        return self.calls[i][1]


class NotificationTest(unittest.TestCase):
    def setUp(self):
        DB.clear()
        DB.update(users={}, subs=[], areas={}, cameras={})
        self.push = Pusher()
        for p in (mock.patch.object(Notification, 'webpush', self.push),
                  mock.patch.object(Notification, '_start', lambda fn, *args: fn(*args)),
                  mock.patch.object(Notification.time, 'sleep')):
            p.start()
            self.addCleanup(p.stop)
        add_user('jarda', 1, admin=True, alert=True, info=False)
        add_user('pepa', 2, alert=True, info=True)
        add_user('eva', 3, alert=False, info=False)
        add_device(1, 'https://push/jarda-phone')
        add_device(1, 'https://push/jarda-pc')
        add_device(2, 'https://push/pepa-phone')
        add_device(3, 'https://push/eva-phone')

    # ---------------- who gets what ----------------
    def test_alert_goes_to_every_device_of_users_with_alerts_on(self):
        Notification.camera_offline('Garáž', datetime(2026, 12, 9, 14, 30))
        self.assertEqual(sorted(self.push.endpoints()),
                         ['https://push/jarda-pc', 'https://push/jarda-phone', 'https://push/pepa-phone'])

    def test_info_goes_only_to_users_with_info_on(self):
        Notification.camera_guard('Garáž', True, datetime(2026, 12, 9, 14, 32))
        self.assertEqual(self.push.endpoints(), ['https://push/pepa-phone'])

    def test_test_notification_goes_to_the_users_own_devices_whatever_the_switches(self):
        Notification.send_test('eva')
        self.assertEqual(self.push.endpoints(), ['https://push/eva-phone'])
        self.assertTrue(self.push.payload()['title'])

    # ---------------- what is sent ----------------
    def test_sensor_alarm(self):
        Notification.alarm(42, 'Garáž', 'Dveře', None, datetime(2026, 12, 9, 14, 32))
        payload = self.push.payload()
        self.assertEqual(payload['title'], '🚨 Poplach – Garáž')
        self.assertEqual(payload['body'], 'Dveře · 14:32')
        self.assertEqual(payload['url'], '/events?alarm=42')
        self.assertEqual(payload['tag'], 'alarm-Garáž')
        kwargs = self.push.calls[-1][2]
        self.assertEqual(kwargs['headers']['Urgency'], 'high')
        self.assertEqual(kwargs['ttl'], 3600)
        self.assertEqual(kwargs['vapid_claims'], {'sub': 'mailto:admin@example.com'})

    def test_camera_alarm(self):
        Notification.alarm(43, 'Garáž', 'Garáž – pohyb', 'Garáž', datetime(2026, 12, 9, 14, 32))
        self.assertEqual(self.push.payload()['body'], 'Pohyb na kameře Garáž · 14:32')

    def test_alarm_with_its_first_snapshot(self):
        link = '/api/snapshots/0b6c?exp=1&sig=abc'
        Notification.alarm(43, 'Garáž', 'Garáž – pohyb', 'Garáž', datetime(2026, 12, 9, 14, 32), image=link)
        self.assertEqual(self.push.payload()['image'], link)
        Notification.alarm(44, 'Garáž', 'Dveře')
        self.assertNotIn('image', self.push.payload())

    def test_low_disk_goes_to_the_admins_who_want_info(self):
        Notification.disk_low(12)
        self.assertEqual(self.push.calls, [])  # jarda, the admin, has info off
        DB['users']['jarda']['NotifyInfo'] = 1
        Notification.disk_low(12)
        self.assertEqual(sorted(self.push.endpoints()), ['https://push/jarda-pc', 'https://push/jarda-phone'])
        payload = self.push.payload()
        self.assertEqual(payload['title'], '⚠️ Málo místa na disku')
        self.assertEqual(payload['body'], 'Smazáno 12 nejstarších snímků z poplachů')
        self.assertEqual(payload['url'], '/events')

    def test_other_notifications_are_normal_urgency_and_open_the_dashboard(self):
        Notification.camera_offline('Garáž', datetime(2026, 12, 9, 14, 30))
        payload = self.push.payload()
        self.assertEqual((payload['title'], payload['body'], payload['url']),
                         ('⚠️ Kamera Garáž offline', 'od 14:30', '/'))
        self.assertEqual(self.push.calls[-1][2]['headers']['Urgency'], 'normal')

    def test_camera_online(self):
        Notification.camera_online('Garáž', datetime(2026, 12, 9, 14, 40))
        self.assertEqual((self.push.payload()['title'], self.push.payload()['body']),
                         ('✅ Kamera Garáž zase online', 'od 14:40'))

    def test_arming_failed(self):
        Notification.arm_failed('Alarm kamery Garáž se nepodařilo zapnout.')
        self.assertEqual(self.push.payload()['title'], '⚠️ Zastřežení selhalo')
        self.assertEqual(self.push.payload()['body'], 'Alarm kamery Garáž se nepodařilo zapnout.')
        self.assertEqual(len(self.push.calls), 3)  # an alert

    def test_camera_switched_by_hand(self):
        Notification.camera_guard('Garáž', False, datetime(2026, 12, 9, 14, 32))
        self.assertEqual((self.push.payload()['title'], self.push.payload()['body']),
                         ('📷 Kamera Garáž nehlídá', '14:32'))

    # ---------------- armed / disarmed ----------------
    def zones(self, **statuses):
        DB['areas'] = {i: {'AreaID': i, 'AreaName': name, 'Status': status}
                       for i, (name, status) in enumerate(statuses.items(), start=1)}

    def test_securing_the_whole_house(self):
        self.zones(Garáž='unsecured', Dům='unsecured')
        before = {a['AreaID']: a['Status'] for a in DB['areas'].values()}
        self.zones(Garáž='secured', Dům='secured')
        Notification.zones_changed(before, datetime(2026, 12, 9, 14, 32))
        self.assertEqual((self.push.payload()['title'], self.push.payload()['body']),
                         ('🔒 Zastřeženo', 'Celý dům · 14:32'))
        self.assertEqual(self.push.payload()['tag'], 'arming-Celý dům')

    def test_securing_one_zone_names_it(self):
        self.zones(Garáž='unsecured', Dům='unsecured')
        before = {a['AreaID']: a['Status'] for a in DB['areas'].values()}
        self.zones(Garáž='secured', Dům='unsecured')
        Notification.zones_changed(before, datetime(2026, 12, 9, 14, 32))
        self.assertEqual(self.push.payload()['body'], 'Garáž · 14:32')
        self.assertEqual(self.push.payload()['tag'], 'arming-Garáž')

    def test_disarming_after_an_alarm(self):
        self.zones(Garáž='alert', Dům='secured')
        before = {a['AreaID']: a['Status'] for a in DB['areas'].values()}
        self.zones(Garáž='unsecured', Dům='unsecured')
        Notification.zones_changed(before, datetime(2026, 12, 9, 14, 32))
        self.assertEqual((self.push.payload()['title'], self.push.payload()['body']),
                         ('🔓 Odstřeženo', 'Celý dům · 14:32'))

    def test_alarm_or_no_change_sends_no_info(self):
        self.zones(Garáž='secured')
        before = {a['AreaID']: a['Status'] for a in DB['areas'].values()}
        self.zones(Garáž='alert')
        Notification.zones_changed(before)
        Notification.zones_changed(None)
        self.assertEqual(self.push.calls, [])

    # ---------------- delivery ----------------
    def test_gone_device_is_deleted(self):
        for status in (404, 410):
            self.push.fail['https://push/pepa-phone'] = [status]
            Notification.camera_offline('Garáž', datetime(2026, 12, 9, 14, 30))
            self.assertNotIn('https://push/pepa-phone', [s['Endpoint'] for s in DB['subs']])
            add_device(2, 'https://push/pepa-phone')

    def test_busy_push_service_is_retried_once(self):
        self.push.fail['https://push/pepa-phone'] = [503]
        Notification.camera_offline('Garáž', datetime(2026, 12, 9, 14, 30))
        self.assertEqual(self.push.endpoints().count('https://push/pepa-phone'), 2)
        self.assertIsNotNone(_subs_of(2)[0]['LastSuccessAt'])

    def test_second_failure_is_only_logged(self):
        self.push.fail['https://push/pepa-phone'] = [429, 500]
        Notification.camera_offline('Garáž', datetime(2026, 12, 9, 14, 30))
        self.assertEqual(self.push.endpoints().count('https://push/pepa-phone'), 2)
        self.assertEqual(len(_subs_of(2)), 1)  # kept
        self.assertIsNone(_subs_of(2)[0]['LastSuccessAt'])

    def test_other_errors_are_not_retried_and_do_not_stop_the_others(self):
        self.push.fail['https://push/jarda-phone'] = [403]
        Notification.camera_offline('Garáž', datetime(2026, 12, 9, 14, 30))
        self.assertEqual(self.push.endpoints().count('https://push/jarda-phone'), 1)
        self.assertIn('https://push/pepa-phone', self.push.endpoints())

    def test_successful_delivery_is_recorded(self):
        Notification.camera_offline('Garáž', datetime(2026, 12, 9, 14, 30))
        self.assertIsNotNone(_subs_of(2)[0]['LastSuccessAt'])

    def test_never_raises(self):
        with mock.patch.object(_query, 'get_allUsers', side_effect=RuntimeError('db down')):
            Notification.camera_offline('Garáž', datetime(2026, 12, 9, 14, 30))
            Notification.send_test('jarda')

    def test_without_vapid_keys_nothing_is_sent(self):
        with mock.patch.dict(os.environ, {'VAPID_PRIVATE_KEY': ''}):
            Notification.camera_offline('Garáž', datetime(2026, 12, 9, 14, 30))
        self.assertEqual(self.push.calls, [])

    def test_sending_runs_outside_the_caller(self):
        started = []
        with mock.patch.object(Notification, '_start', lambda fn, *args: started.append(fn)):
            Notification.camera_offline('Garáž', datetime(2026, 12, 9, 14, 30))
        self.assertEqual(len(started), 1)
        self.assertEqual(self.push.calls, [])



class DeliveryThreadTest(unittest.TestCase):
    """Alarms come from RPi.GPIO's own C thread, where a gevent greenlet would
    never be scheduled: delivery runs in one real OS thread of its own."""

    def test_jobs_run_in_a_native_worker_thread(self):
        import threading
        done = threading.Event()
        seen = []

        def job(x):
            seen.append((x, threading.get_ident()))
            done.set()

        caller = threading.get_ident()
        Notification._start(job, 7)
        self.assertTrue(done.wait(5), 'job never ran')
        self.assertEqual(seen[0][0], 7)
        self.assertNotEqual(seen[0][1], caller)

    def test_does_not_depend_on_threading_thread(self):
        """Under gevent threading.Thread is a greenlet: started from the GPIO
        callback thread it never runs. Simulated: a Thread that never starts."""
        import threading

        class NeverRuns:
            def __init__(self, *a, **k):
                self.daemon = True

            def start(self):
                pass

        done = threading.Event()
        with mock.patch.object(threading, 'Thread', NeverRuns):
            Notification._start(done.set)
        self.assertTrue(done.wait(5), 'delivery waited on a thread that never runs')

    def test_a_failing_job_does_not_stop_the_worker(self):
        import threading
        done = threading.Event()
        Notification._start(lambda: 1 / 0)
        Notification._start(done.set)
        self.assertTrue(done.wait(5))


if __name__ == '__main__':
    unittest.main()
