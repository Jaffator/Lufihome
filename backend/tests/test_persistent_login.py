"""Persistent login (refresh token) tests.

Needs Flask, Flask-JWT-Extended, Flask-SocketIO, Flask-CORS and gevent.
Run from backend/: python -m unittest discover tests
"""
import os
import sys
import types
import unittest
from datetime import timedelta
from unittest import mock

from werkzeug.security import generate_password_hash

os.environ.setdefault('FLASK_SECRET_KEY', 'test-secret')
os.environ.setdefault('JWT_SECRET_KEY', 'test-jwt-secret')

# Blueprints import the DB and hardware modules at import time: stub them.
USERS = {}


def _get_user(name):
    return [USERS[name]] if name in USERS else []


def _bump(userid):
    for u in USERS.values():
        if u['UserID'] == int(userid):
            u['TokenVersion'] += 1


_query = types.ModuleType('modules.query')
_query.get_User = _get_user
_query.bump_TokenVersion = _bump
_query.update_User_Pass = lambda passw, userid: None
_modules = types.ModuleType('modules')
_modules.__path__ = []
_modules.query = _query
for name in ('AlarmFunctions', 'GarageGate', 'Notification', 'LoopAlarmEvent', 'database',
             'cameras', 'go2rtc', 'camera_alarm', 'event_log', 'snapshots'):
    m = mock.MagicMock()
    setattr(_modules, name, m)
    sys.modules['modules.' + name] = m
sys.modules['modules'] = _modules
sys.modules['modules.query'] = _query
_classes = types.ModuleType('classes')
_classes.__path__ = []
_classes.temperature = types.ModuleType('classes.temperature')
sys.modules['classes'] = _classes
sys.modules['classes.temperature'] = _classes.temperature
for name in ('RPi', 'RPi.GPIO'):
    sys.modules.setdefault(name, mock.MagicMock())

from web import create_app  # noqa: E402

HOST = 'www.lufihome.cz'


class PersistentLoginTest(unittest.TestCase):
    def setUp(self):
        USERS.clear()
        USERS['jarda'] = {'UserID': 1, 'UserName': 'jarda', 'AccountType': 'admin',
                          'Pass': generate_password_hash('heslo'), 'TokenVersion': 0}
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.client = self.app.test_client()

    def _cookie(self, name, path='/'):
        c = self.client.get_cookie(name, domain='lufihome.cz', path=path)
        return c.value if c else None

    def _login(self):
        r = self.client.post('/api/auth/login', base_url='https://' + HOST,
                             json={'username': 'jarda', 'password': 'heslo'})
        self.assertEqual(r.status_code, 201)
        return r

    def _refresh(self):
        return self.client.post('/api/auth/refresh', base_url='https://' + HOST,
                                headers={'X-CSRF-TOKEN': self._cookie('csrf_refresh_token') or ''})

    def test_login_sets_persistent_refresh_cookie(self):
        r = self._login()
        cookies = r.headers.getlist('Set-Cookie')
        refresh = [c for c in cookies if c.startswith('refresh_token_cookie=')]
        self.assertEqual(len(refresh), 1)
        self.assertIn('HttpOnly', refresh[0])
        self.assertIn('Max-Age=', refresh[0])  # survives closing the browser
        self.assertIn('Path=/api/auth/refresh', refresh[0])
        # no cookie may end with the browser session, or the login is lost
        for c in cookies:
            self.assertIn('Max-Age=', c, c.split('=')[0])

    def test_refresh_issues_new_access_token(self):
        self._login()
        self.client.delete_cookie('access_token_cookie', domain='lufihome.cz')
        r = self._refresh()
        self.assertEqual(r.status_code, 200)
        self.assertIsNotNone(self._cookie('access_token_cookie'))
        self.assertEqual(r.get_json()['username'], 'jarda')

    def test_refresh_without_csrf_header_is_refused(self):
        self._login()
        r = self.client.post('/api/auth/refresh', base_url='https://' + HOST)
        self.assertEqual(r.status_code, 401)

    def test_logout_everywhere_invalidates_refresh_token(self):
        self._login()
        csrf = self._cookie('csrf_refresh_token')
        refresh = self._cookie('refresh_token_cookie', path='/api/auth/refresh')
        USERS['jarda']['TokenVersion'] += 1  # e.g. password changed
        self.client.set_cookie('refresh_token_cookie', refresh, domain='lufihome.cz',
                               path='/api/auth/refresh')
        r = self.client.post('/api/auth/refresh', base_url='https://' + HOST,
                             headers={'X-CSRF-TOKEN': csrf})
        self.assertEqual(r.status_code, 401)

    def test_refresh_for_deleted_user_is_refused(self):
        self._login()
        del USERS['jarda']
        self.assertEqual(self._refresh().status_code, 401)

    def test_logout_all_bumps_version(self):
        self._login()
        r = self.client.post('/api/auth/logoutAll', base_url='https://' + HOST,
                             headers={'X-CSRF-TOKEN': self._cookie('csrf_access_token')})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(USERS['jarda']['TokenVersion'], 1)

    # checktoken guards the camera stream (nginx auth_request on /api/ws)
    def _checktoken(self):
        return self.client.get('/api/auth/checktoken', base_url='https://' + HOST)

    def test_checktoken_accepts_fresh_login(self):
        self._login()
        self.assertEqual(self._checktoken().status_code, 200)

    def test_checktoken_without_login_is_refused(self):
        self.assertEqual(self._checktoken().status_code, 401)

    def test_checktoken_refuses_access_token_after_logout_everywhere(self):
        self._login()
        USERS['jarda']['TokenVersion'] += 1  # e.g. "log out everywhere" on another device
        self.assertEqual(self._checktoken().status_code, 401)

    def test_checktoken_refuses_deleted_user(self):
        self._login()
        del USERS['jarda']
        self.assertEqual(self._checktoken().status_code, 401)

    def test_checktoken_accepts_slid_access_token(self):
        # blueprints renew an access token that expires within 30 minutes
        sys.modules['modules.GarageGate'].refresh_gate_state = lambda: {}
        self.app.config['JWT_ACCESS_TOKEN_EXPIRES'] = timedelta(minutes=10)
        self._login()
        before = self._cookie('access_token_cookie')
        r = self.client.get('/api/getGateState', base_url='https://' + HOST)
        self.assertEqual(r.status_code, 200)
        self.assertNotEqual(self._cookie('access_token_cookie'), before)
        self.assertEqual(self._checktoken().status_code, 200)

    def test_checktoken_accepts_refreshed_access_token(self):
        self._login()
        self.client.delete_cookie('access_token_cookie', domain='lufihome.cz')
        self.assertEqual(self._refresh().status_code, 200)
        self.assertEqual(self._checktoken().status_code, 200)


if __name__ == '__main__':
    unittest.main()
