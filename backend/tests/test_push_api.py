"""Web Push devices and notification switches through the Flask API (issue #18).

Reuses the in-memory DB of test_cameras_api (modules.Notification is a mock
there) and the push subscription fakes of test_notification.
Run from backend/: python -m unittest tests.test_push_api
"""
import importlib.util
import os
import unittest
from datetime import datetime
from unittest import mock

from flask_jwt_extended import create_access_token

from tests.test_cameras_api import BACKEND, DB, CamerasApiBase, SocketIO_events, _query
from tests.test_notification import _subs, add_device

from modules import AlarmFunctions, Notification  # mocks


def _upsert(userID, endpoint, p256dh, auth, name):
    for s in _subs():
        if s['Endpoint'] == endpoint:
            s.update(UserID=userID, P256dh=p256dh, Auth=auth, DeviceName=name)
            return
    _subs().append({'Id': max([s['Id'] for s in _subs()] + [0]) + 1, 'UserID': userID, 'Endpoint': endpoint,
                    'P256dh': p256dh, 'Auth': auth, 'DeviceName': name,
                    'CreatedAt': datetime(2026, 12, 9, 10, 0), 'LastSuccessAt': None})


def _delete(subID, userID):
    DB['subs'] = [s for s in _subs() if not (s['Id'] == int(subID) and s['UserID'] == int(userID))]


def _counts():
    counts = {}
    for s in _subs():
        counts[s['UserID']] = counts.get(s['UserID'], 0) + 1
    return counts


def _new_user(name, email, passw, alert, info, accountType):
    DB['users'][name] = {'UserID': len(DB['users']) + 10, 'UserName': name, 'email': email, 'Pass': passw,
                         'NotifyAlert': alert, 'NotifyInfo': info, 'AccountType': accountType, 'TokenVersion': 0}


def _update_user(name, email, alert, info, accountType, userID):
    for key, u in list(DB['users'].items()):
        if u['UserID'] == int(userID):
            u.update(UserName=name, email=email, NotifyAlert=alert, NotifyInfo=info, AccountType=accountType)


_query.upsert_PushSubscription = _upsert
_query.delete_PushSubscription = _delete
_query.get_PushSubscription_counts = _counts
_query.set_newUser = _new_user
_query.update_User = _update_user

SUBSCRIPTION = {'endpoint': 'https://fcm.googleapis.com/fcm/send/abc',
                'keys': {'p256dh': 'BPk3', 'auth': 'x9Y'}}


class PushApiTest(CamerasApiBase):
    def setUp(self):
        super().setUp()
        DB['subs'] = []
        DB['users']['jarda'].update(email='j@x', NotifyAlert=1, NotifyInfo=0)
        DB['users']['pepa'] = {'UserID': 2, 'UserName': 'pepa', 'AccountType': 'user', 'Pass': '',
                               'TokenVersion': 0, 'email': 'p@x', 'NotifyAlert': 1, 'NotifyInfo': 1}
        Notification.reset_mock()

    def as_pepa(self):
        with self.app.app_context():
            token = create_access_token('pepa', additional_claims={'tv': 0})
        self.auth = {'Authorization': 'Bearer ' + token}

    def subscribe(self, subscription=SUBSCRIPTION, name='Android · Chrome'):
        return self.post('/api/push/subscribe', {'subscription': subscription, 'deviceName': name})

    # ---------------- key ----------------
    def test_public_key_is_given_to_logged_in_users(self):
        with mock.patch.dict(os.environ, {'VAPID_PUBLIC_KEY': 'BPublicKey'}):
            self.assertEqual(self.get('/api/push/key').get_json(), {'publicKey': 'BPublicKey'})
            self.assertEqual(self.client.get('/api/push/key').status_code, 401)

    def test_missing_public_key_is_an_error(self):
        with mock.patch.dict(os.environ, {'VAPID_PUBLIC_KEY': ''}):
            self.assertEqual(self.get('/api/push/key').status_code, 503)

    # ---------------- subscribe ----------------
    def test_device_is_stored_for_the_logged_in_user(self):
        r = self.subscribe()
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual([(s['UserID'], s['Endpoint'], s['P256dh'], s['Auth'], s['DeviceName']) for s in _subs()],
                         [(1, SUBSCRIPTION['endpoint'], 'BPk3', 'x9Y', 'Android · Chrome')])

    def test_same_device_again_is_updated_not_added(self):
        self.subscribe()
        self.subscribe(dict(SUBSCRIPTION, keys={'p256dh': 'new', 'auth': 'new'}))
        self.assertEqual(len(_subs()), 1)
        self.assertEqual(_subs()[0]['P256dh'], 'new')

    def test_device_taken_over_by_another_user_moves_to_them(self):
        self.subscribe()
        self.as_pepa()
        self.subscribe()
        self.assertEqual([s['UserID'] for s in _subs()], [2])

    def test_invalid_subscription_is_refused(self):
        bad = [{}, {'endpoint': 'http://insecure', 'keys': SUBSCRIPTION['keys']},
               {'endpoint': SUBSCRIPTION['endpoint'], 'keys': {'p256dh': 'x'}},
               {'endpoint': SUBSCRIPTION['endpoint'], 'keys': {'p256dh': 'x', 'auth': 5}},
               {'endpoint': 'https://' + 'a' * 600, 'keys': SUBSCRIPTION['keys']}]
        for subscription in bad:
            self.assertEqual(self.subscribe(subscription).status_code, 400, subscription)
        self.assertEqual(_subs(), [])

    def test_device_name_is_trimmed(self):
        self.subscribe(name='x' * 300)
        self.assertEqual(len(_subs()[0]['DeviceName']), 100)

    def test_requires_login(self):
        r = self.client.post('/api/push/subscribe', json={'subscription': SUBSCRIPTION})
        self.assertEqual(r.status_code, 401)

    # ---------------- my devices ----------------
    def test_lists_only_my_devices(self):
        self.subscribe()
        add_device(2, 'https://push/pepa-phone')
        devices = self.get('/api/push/devices').get_json()
        self.assertEqual([(d['Id'], d['DeviceName'], d['Endpoint']) for d in devices],
                         [(1, 'Android · Chrome', SUBSCRIPTION['endpoint'])])
        self.assertIn('LastSuccessAt', devices[0])
        self.assertNotIn('Auth', devices[0])

    def test_removes_only_my_device(self):
        add_device(2, 'https://push/pepa-phone')
        pepas = _subs()[0]['Id']
        self.subscribe()
        mine = _subs()[1]['Id']
        self.post('/api/push/remove', {'Id': pepas})
        self.assertEqual(self.post('/api/push/remove', {'Id': True}).status_code, 400)
        self.post('/api/push/remove', {'Id': mine})
        self.assertEqual([s['UserID'] for s in _subs()], [2])

    def test_test_notification_goes_to_me(self):
        r = self.post('/api/push/test')
        self.assertEqual(r.status_code, 200)
        Notification.send_test.assert_called_once_with('jarda')

    # ---------------- users: the switches replace SendMsg and Pushbullet ----------------
    def test_users_list_shows_device_count_not_passwords(self):
        self.subscribe()
        add_device(1, 'https://push/jarda-pc')
        users = {u['UserName']: u for u in self.get('/api/getUsers').get_json()}
        self.assertEqual(users['jarda']['Devices'], 2)
        self.assertEqual(users['pepa']['Devices'], 0)
        self.assertEqual(users['jarda']['Pass'], '')

    def test_user_switches_are_saved(self):
        r = self.post('/api/updateUser', {'UserID': 2, 'UserName': 'pepa', 'email': 'p@x',
                                          'NotifyAlert': False, 'NotifyInfo': True, 'AccountType': 'user'})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual((DB['users']['pepa']['NotifyAlert'], DB['users']['pepa']['NotifyInfo']), (0, 1))

    def test_new_user_gets_alerts_on_and_info_off_by_default(self):
        r = self.post('/api/newUser', {'UserName': 'eva', 'Email': 'e@x', 'Pass': 'secret', 'AccountType': 'user'})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual((DB['users']['eva']['NotifyAlert'], DB['users']['eva']['NotifyInfo']), (1, 0))



_spec = importlib.util.spec_from_file_location('alarm_event_under_test',
                                               os.path.join(BACKEND, 'modules', 'LoopAlarmEvent.py'))
LoopAlarmEvent = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(LoopAlarmEvent)


class AlarmNotificationTest(CamerasApiBase):
    """LoopAlarmEvent.alert (real) sends the alarm as a Web Push."""

    def setUp(self):
        super().setUp()
        DB['alarm_log'] = []
        _query.get_AreaName_byID = lambda aid: [{'AreaName': DB['areas'][aid]['AreaName']}]
        _query.get_sensor_name_by_id = lambda sid: DB['sensors'][sid]['Name']
        _query.set_Actual_areaStatus = lambda aid, status: DB['areas'][aid].update(Status=status)

        def log(sid, aid, cameraID=None):
            DB['alarm_log'].append((sid, aid))
            return 40 + len(DB['alarm_log'])

        _query.set_Alert_Log = log
        for name in ('broadcast_updatedAlarmEvent', 'broadcast_updatedAreas'):
            p = mock.patch.object(SocketIO_events, name, create=True)
            p.start()
            self.addCleanup(p.stop)
        Notification.reset_mock()
        AlarmFunctions.reset_mock()
        # snapshots: test_events_api; here the zone has nothing to take
        p = mock.patch.object(LoopAlarmEvent.snapshots, 'capture_alarm',
                              lambda eventID, areaID, notify: LoopAlarmEvent.snapshots._notify(notify, None))
        p.start()
        self.addCleanup(p.stop)

    def test_sensor_alarm_is_sent_with_its_log_entry(self):
        DB['sensors'][900] = {'SensorID': 900, 'Name': 'Dveře', 'Type': 'magnet', 'DigitalPin': 17}
        LoopAlarmEvent.alert(900, 3)
        Notification.alarm.assert_called_once_with(41, 'Zóna 3', 'Dveře', None, image=None)
        self.assertEqual(DB['areas'][3]['Status'], 'alert')

    def test_camera_alarm_names_the_camera(self):
        cid = self.add()
        LoopAlarmEvent.alert(DB['cameras'][cid]['SensorID'], 3)
        Notification.alarm.assert_called_once_with(41, 'Zóna 3', 'Garáž – pohyb', 'Garáž', image=None)

    def test_failed_notification_does_not_stop_the_alarm(self):
        DB['sensors'][900] = {'SensorID': 900, 'Name': 'Dveře', 'Type': 'magnet', 'DigitalPin': 17}
        Notification.alarm.side_effect = RuntimeError('boom')
        try:
            LoopAlarmEvent.alert(900, 3)
        finally:
            Notification.alarm.side_effect = None
        AlarmFunctions.set_unread_msg.assert_called_once_with('alarm', True)
        SocketIO_events.broadcast_updatedAreas.assert_called()


if __name__ == '__main__':
    unittest.main()
