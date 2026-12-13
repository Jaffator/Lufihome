"""Hotfix of the three critical holes from the code review (2026-12-10).

- Socket.IO lets in only logged-in users.
- Changing endpoints take POST only (no cross-site GET disarm / gate).
- CORS answers only our own origins, cookies are SameSite=Lax.
- Clients cannot ask Socket.IO / pushSetting to broadcast AlarmCode.

Reuses the stubs of test_persistent_login.
Run from backend/: python -m unittest tests.test_security_hotfix
"""
import unittest
from unittest import mock

from tests import test_persistent_login as base
from tests.test_persistent_login import HOST, USERS

from web import socketio, SocketIO_events

BASE = 'https://' + HOST


class SecurityHotfixTest(base.PersistentLoginTest):
    # run only the tests below, not the inherited persistent-login ones
    def run(self, result=None):
        if not self._testMethodName.startswith('test_hotfix_'):
            return None
        return super().run(result)

    def _socket(self):
        # the login cookies are on .lufihome.cz: send them like the browser does
        token = self._cookie('access_token_cookie')
        headers = {'Cookie': 'access_token_cookie=' + token} if token else {}
        return socketio.test_client(self.app, headers=headers)

    def test_hotfix_socket_refuses_without_login(self):
        self.assertFalse(self._socket().is_connected())

    def test_hotfix_socket_accepts_logged_in_user(self):
        self._login()
        self.assertTrue(self._socket().is_connected())

    def test_hotfix_socket_refuses_after_logout_everywhere(self):
        self._login()
        USERS['jarda']['TokenVersion'] += 1
        self.assertFalse(self._socket().is_connected())

    def test_hotfix_socket_refuses_deleted_user(self):
        self._login()
        USERS.clear()
        self.assertFalse(self._socket().is_connected())

    def test_hotfix_changing_endpoints_refuse_get(self):
        self._login()
        for url in ('/api/disarm', '/api/turnOffSirene', '/api/gateSwitch', '/reinit_alarm',
                    '/api/updateAreas', '/api/newUser', '/api/updateUserPass', '/api/setSetting',
                    '/api/auth/login', '/api/auth/logout'):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url, base_url=BASE).status_code, 405)

    def test_hotfix_disarm_needs_the_csrf_header(self):
        self._login()
        self.assertEqual(self.client.post('/api/disarm', base_url=BASE).status_code, 401)

    def test_hotfix_cookies_are_samesite_lax(self):
        r = self._login()
        cookies = r.headers.getlist('Set-Cookie')
        self.assertTrue(cookies)
        for c in cookies:
            self.assertIn('SameSite=Lax', c)

    def test_hotfix_cors_only_for_own_origin(self):
        own = self.client.get('/api/auth/gettest', base_url=BASE, headers={'Origin': 'https://www.lufihome.cz'})
        self.assertEqual(own.headers.get('Access-Control-Allow-Origin'), 'https://www.lufihome.cz')
        foreign = self.client.get('/api/auth/gettest', base_url=BASE, headers={'Origin': 'https://evil.example'})
        self.assertIsNone(foreign.headers.get('Access-Control-Allow-Origin'))

    def test_hotfix_alarm_code_is_never_broadcast(self):
        with mock.patch.object(SocketIO_events, 'broadcast_setting') as broadcast, \
                mock.patch.object(SocketIO_events.query, 'get_Setting', create=True,
                                  return_value=[{'Name': 'AlarmCode', 'Value': 'hash'}]):
            self._login()
            sock = self._socket()
            sock.emit('pushSetting', ['AlarmCode'])
            broadcast.assert_not_called()


if __name__ == '__main__':
    unittest.main()
