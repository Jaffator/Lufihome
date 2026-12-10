"""Cameras in Setting and on the Dashboard (issue #15), through the Flask API.

The DB is an in-memory fake, go2rtc a fake registry, the camera probe a stub.
Needs Flask, Flask-JWT-Extended, Flask-SocketIO, Flask-CORS, gevent, cryptography.
Run from backend/: python -m unittest tests.test_cameras_api
"""
import os
import sys
import types
import unittest
from unittest import mock

from cryptography.fernet import Fernet

os.environ.setdefault('FLASK_SECRET_KEY', 'test-secret')
os.environ.setdefault('JWT_SECRET_KEY', 'test-jwt-secret')
os.environ.setdefault('FERNET_KEY', Fernet.generate_key().decode())

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------------- in-memory DB behind a fake modules.query ----------------
DB = {}


def _reset_db():
    DB.clear()
    DB.update(cameras={}, sensors={}, areadef=[], settings={'TapoCloudPassword': ''}, events=[], unread=[],
              areas={a: {'AreaID': a, 'AreaName': 'Zóna %d' % a, 'Switch': 0, 'Status': 'unsecured'}
                     for a in (1, 2, 3)},
              users={'jarda': {'UserID': 1, 'UserName': 'jarda', 'AccountType': 'admin',
                               'Pass': '', 'TokenVersion': 0}},
              next_id=1)


def _new_id():
    DB['next_id'] += 1
    return DB['next_id']


_query = types.ModuleType('modules.query')
_query.get_User = lambda name: [DB['users'][name]] if name in DB['users'] else []


def _bump(userid):
    for u in DB['users'].values():
        if u['UserID'] == int(userid):
            u['TokenVersion'] += 1


_query.bump_TokenVersion = _bump
_query.update_User_Pass = lambda passw, userid: _bump(userid)


def _delete_user(userid):
    for name, u in list(DB['users'].items()):
        if u['UserID'] == int(userid):
            del DB['users'][name]


_query.delete_User = _delete_user
_query.get_Cameras = lambda: [dict(c) for c in sorted(DB['cameras'].values(), key=lambda c: c['CameraID'])]
_query.get_Camera = lambda cid: dict(DB['cameras'][int(cid)]) if int(cid) in DB['cameras'] else None


def _insert_camera(name, host, username, password, sensorID):
    cid = _new_id()
    DB['cameras'][cid] = {'CameraID': cid, 'Name': name, 'Host': host, 'Username': username,
                          'Password': password, 'StreamID': 'cam%d' % cid, 'SensorID': sensorID,
                          'ManualOverride': None, 'LastMotion': None}
    return cid


def _update_camera(cid, name, host, username, password):
    DB['cameras'][int(cid)].update(Name=name, Host=host, Username=username, Password=password)


_query.insert_Camera = _insert_camera
_query.update_Camera = _update_camera
_query.delete_Camera = lambda cid: DB['cameras'].pop(int(cid), None)


def _insert_sensor(name, type):
    sid = _new_id()
    DB['sensors'][sid] = {'SensorID': sid, 'Name': name, 'Type': type, 'DigitalPin': None}
    return sid


_query.insert_virtual_Sensor = _insert_sensor
_query.update_Sensor_Name = lambda sid, name: DB['sensors'][sid].update(Name=name)
_query.delete_Sensor = lambda sid: DB['sensors'].pop(int(sid), None)
_query.get_sensor_type_by_id = lambda sid: DB['sensors'].get(int(sid), {}).get('Type')
_query.get_AreaIDs_by_sensorID = lambda sid: [a for s, a in DB['areadef'] if s == sid]


def _set_areas(sid, areaIDs):
    DB['areadef'] = [(s, a) for s, a in DB['areadef'] if s != sid] + [(sid, a) for a in areaIDs]


_query.set_Sensor_Areas = _set_areas
_query.get_Setting = lambda name: [{'Name': name, 'Value': DB['settings'][name]}] if name in DB['settings'] else []
_query.set_Setting = lambda name, value: DB['settings'].__setitem__(name, value)
_query.update_Sensor = mock.MagicMock()
_query.get_Areas = lambda: [dict(a) for a in DB['areas'].values()]
_query.update_Areas = lambda aid, name, switch, status: DB['areas'][int(aid)].update(
    AreaName=name, Switch=switch, Status=status)
_query.set_Camera_ManualOverride = lambda cid, value: DB['cameras'][int(cid)].update(ManualOverride=value)
_query.set_Camera_LastMotion = lambda cid, when: DB['cameras'][int(cid)].update(LastMotion=when)


def _insert_event(type, areaName, sensorName, cameraID, userName, detail):
    eventID = 500 + len(DB['events'])
    DB['events'].append({'AlarmEventID': eventID, 'Type': type, 'AreaName': areaName, 'SensorName': sensorName,
                         'CameraID': cameraID, 'UserName': userName, 'Detail': detail, 'TimeStamp': None})
    return eventID


def events(type=None):
    """The fake log as (Type, SensorName, CameraID, UserName, Detail), optionally of one Type."""
    return [(e['Type'], e['SensorName'], e['CameraID'], e['UserName'], e['Detail'])
            for e in DB['events'] if type in (None, e['Type'])]


_query.insert_Event = _insert_event
_query.get_allUsers = lambda: [dict(u) for u in DB['users'].values()]
_query.set_unreadMsg = lambda user, type, eventID: DB['unread'].append((user, type, eventID))

_modules = types.ModuleType('modules')
_modules.__path__ = [os.path.join(BACKEND, 'modules')]  # real cameras, go2rtc, rtsp_probe
_modules.query = _query
sys.modules['modules'] = _modules
sys.modules['modules.query'] = _query
for name in ('AlarmFunctions', 'GarageGate', 'Notification', 'LoopAlarmEvent', 'database'):
    m = mock.MagicMock()
    setattr(_modules, name, m)
    sys.modules['modules.' + name] = m
_classes = types.ModuleType('classes')
_classes.__path__ = []
_classes.temperature = types.ModuleType('classes.temperature')
sys.modules['classes'] = _classes
sys.modules['classes.temperature'] = _classes.temperature
for name in ('RPi', 'RPi.GPIO'):
    sys.modules.setdefault(name, mock.MagicMock())

from flask_jwt_extended import create_access_token  # noqa: E402

from modules import cameras  # noqa: E402
from web import create_app, SocketIO_events  # noqa: E402


class FakeRegistry:
    def __init__(self):
        self.streams = {}
        self.restarts = 0
        self.fail = False

    def sync(self, wanted):
        if self.fail:
            raise cameras.go2rtc.Go2rtcError('down')
        self.streams = dict(wanted)

    def restart(self):
        self.restarts += 1
        self.streams = {}


CAMERA = {'Name': 'Garáž', 'Host': '192.168.0.50', 'User': 'tapo', 'Password': 'p@ss/w:rd', 'AreaIDs': [3]}


class CamerasApiBase(unittest.TestCase):
    """App, fakes and helpers; the tests are in subclasses."""

    def setUp(self):
        _reset_db()
        self.registry = FakeRegistry()
        patches = [
            mock.patch.object(cameras, 'registry', self.registry),
            mock.patch.object(cameras.rtsp_probe, 'probe', return_value='ok'),
            mock.patch.object(cameras.rtsp_probe, 'is_reachable', return_value=True),
            mock.patch.object(SocketIO_events, 'broadcast_cameras', create=True),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.probe = cameras.rtsp_probe.probe
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()
        with self.app.app_context():
            token = create_access_token('jarda', additional_claims={'tv': 0})
        self.auth = {'Authorization': 'Bearer ' + token}

    def post(self, url, json=None):
        return self.client.post(url, json=json, headers=self.auth)

    def get(self, url):
        return self.client.get(url, headers=self.auth)

    def add(self, **override):
        r = self.post('/api/cameras/new', dict(CAMERA, **override))
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()['CameraID']



class CamerasApiTest(CamerasApiBase):
    # ---------------- add / edit / delete ----------------
    def test_added_camera_is_registered_in_go2rtc_and_listed_on_dashboard(self):
        cid = self.add()
        stream = 'cam%d' % cid
        self.assertEqual(list(self.registry.streams), [stream])
        self.assertEqual(self.registry.streams[stream],
                         'rtsp://tapo:p%40ss%2Fw%3Ard@192.168.0.50:554/stream1')
        r = self.get('/api/cameras')
        self.assertEqual(r.get_json(), [{'CameraID': cid, 'Name': 'Garáž', 'StreamID': stream,
                                         'online': True, 'offlineSince': None, 'lastMotion': None,
                                         'guarding': False, 'manual': False, 'guardFailed': False, 'alarm': False}])
        SocketIO_events.broadcast_cameras.assert_called()

    def test_added_camera_gets_a_motion_sensor_in_its_zones(self):
        cid = self.add()
        sensor = DB['cameras'][cid]['SensorID']
        self.assertEqual(DB['sensors'][sensor]['Name'], 'Garáž – pohyb')
        self.assertEqual(DB['sensors'][sensor]['Type'], 'Tapo')
        self.assertEqual(DB['areadef'], [(sensor, 3)])

    def test_camera_account_is_stored_encrypted(self):
        cid = self.add()
        row = DB['cameras'][cid]
        self.assertNotIn('p@ss', row['Password'])
        self.assertNotEqual(row['Username'], 'tapo')
        self.assertEqual(cameras.decrypt(row['Password']), 'p@ss/w:rd')

    def test_setting_list_never_returns_the_password(self):
        cid = self.add()
        r = self.get('/api/cameras/setting')
        cam = r.get_json()['cameras'][0]
        self.assertEqual(cam['CameraID'], cid)
        self.assertEqual(cam['User'], 'tapo')
        self.assertEqual(cam['AreaIDs'], [3])
        self.assertNotIn('Password', cam)
        self.assertNotIn('p@ss', r.get_data(as_text=True))

    def test_update_with_empty_password_keeps_the_old_one(self):
        cid = self.add()
        r = self.post('/api/cameras/update', dict(CAMERA, CameraID=cid, Name='Dvůr', Password='', AreaIDs=[1, 2]))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(cameras.decrypt(DB['cameras'][cid]['Password']), 'p@ss/w:rd')
        sensor = DB['cameras'][cid]['SensorID']
        self.assertEqual(DB['sensors'][sensor]['Name'], 'Dvůr – pohyb')
        self.assertEqual(sorted(a for s, a in DB['areadef'] if s == sensor), [1, 2])

    def test_update_with_new_host_changes_the_stream(self):
        cid = self.add()
        self.post('/api/cameras/update', dict(CAMERA, CameraID=cid, Host='192.168.0.60', Password=''))
        self.assertIn('@192.168.0.60:554', self.registry.streams['cam%d' % cid])

    def test_deleted_camera_disappears_with_its_sensor_and_stream(self):
        cid = self.add()
        sensor = DB['cameras'][cid]['SensorID']
        r = self.post('/api/cameras/delete', {'CameraID': cid})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(DB['cameras'], {})
        self.assertNotIn(sensor, DB['sensors'])
        self.assertEqual(DB['areadef'], [])
        self.assertEqual(self.registry.streams, {})
        self.assertEqual(self.get('/api/cameras').get_json(), [])

    def test_invalid_host_is_refused(self):
        for host in ('', 'rtsp://x', 'a b', 'x/y', 'user@host', 'h:554'):
            r = self.post('/api/cameras/new', dict(CAMERA, Host=host))
            self.assertEqual(r.status_code, 400, host)
        self.assertEqual(DB['cameras'], {})

    def test_new_camera_needs_name_user_and_password(self):
        for field in ('Name', 'User', 'Password'):
            r = self.post('/api/cameras/new', dict(CAMERA, **{field: ''}))
            self.assertEqual(r.status_code, 400, field)

    def test_saved_even_if_go2rtc_is_down_but_warns(self):
        self.registry.fail = True
        r = self.post('/api/cameras/new', CAMERA)
        self.assertEqual(r.status_code, 200)
        self.assertIn('warning', r.get_json())
        self.assertEqual(len(DB['cameras']), 1)

    def test_requires_login(self):
        self.assertEqual(self.client.get('/api/cameras').status_code, 401)
        self.assertEqual(self.client.post('/api/cameras/new', json=CAMERA).status_code, 401)

    # ---------------- online / offline ----------------
    def test_offline_camera_is_marked(self):
        a = self.add()
        b = self.add(Name='Dvůr', Host='192.168.0.51')
        cameras.rtsp_probe.is_reachable.side_effect = lambda host, *a, **k: host != '192.168.0.51'
        listed = {c['CameraID']: c for c in self.get('/api/cameras').get_json()}
        self.assertEqual({k: c['online'] for k, c in listed.items()}, {a: True, b: False})
        self.assertIsNone(listed[a]['offlineSince'])
        since = listed[b]['offlineSince']
        self.assertTrue(since)
        # still offline: the time it went offline stays
        again = {c['CameraID']: c for c in self.get('/api/cameras').get_json()}
        self.assertEqual(again[b]['offlineSince'], since)

    def test_account_with_quotes_or_newlines_is_refused(self):
        for user in ('a"b', 'a\r\nX-Evil: 1'):
            r = self.post('/api/cameras/new', dict(CAMERA, User=user))
            self.assertEqual(r.status_code, 400, user)

    # ---------------- connection test ----------------
    def test_connection_test_reports_result(self):
        for result, ok in (('ok', True), ('auth', False), ('unreachable', False)):
            self.probe.return_value = result
            r = self.post('/api/cameras/test', CAMERA)
            self.assertEqual(r.get_json()['result'], result)
            self.assertEqual(r.get_json()['ok'], ok)
            self.assertTrue(r.get_json()['msg'])

    def test_connection_test_of_saved_camera_uses_stored_password(self):
        cid = self.add()
        self.post('/api/cameras/test', dict(CAMERA, CameraID=cid, Password=''))
        self.probe.assert_called_with('192.168.0.50', 'tapo', 'p@ss/w:rd')

    # ---------------- Tapo cloud account ----------------
    def test_tapo_password_stored_encrypted_once(self):
        r = self.post('/api/cameras/tapoAccount', {'Password': 'cloud-secret'})
        self.assertEqual(r.status_code, 200)
        stored = DB['settings']['TapoCloudPassword']
        self.assertNotIn('cloud-secret', stored)
        self.assertEqual(cameras.decrypt(stored), 'cloud-secret')
        self.assertTrue(self.get('/api/cameras/setting').get_json()['tapoPasswordSet'])

    # ---------------- streams closed on logout everywhere ----------------
    def test_logout_everywhere_restarts_go2rtc(self):
        self.add()
        r = self.post('/api/auth/logoutAll')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.registry.restarts, 1)

    def test_deleting_a_user_restarts_go2rtc(self):
        DB['users']['pepa'] = {'UserID': 2, 'UserName': 'pepa', 'AccountType': 'user', 'Pass': '', 'TokenVersion': 0}
        r = self.post('/api/deleteUser', {'UserID': 2})
        self.assertEqual(r.get_json(), True)
        self.assertEqual(self.registry.restarts, 1)

    def test_camera_sensor_cannot_be_deleted_in_sensor_setting(self):
        cid = self.add()
        sensor = DB['cameras'][cid]['SensorID']
        r = self.post('/api/deleteSensor', {'SensorID': sensor})
        self.assertNotEqual(r.get_json(), True)
        self.assertIn(sensor, DB['sensors'])


if __name__ == '__main__':
    unittest.main()
