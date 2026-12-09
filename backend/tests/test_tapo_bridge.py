"""Tapo bridge (deploy/tapo-bridge) and LufiHome's client for it (issue #23).

pytapo is replaced by a fake, so no camera and no pytapo are needed; the
bridge runs as a real HTTP server on a free localhost port.
Run from backend/: python -m unittest tests.test_tapo_bridge
"""
import os
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'deploy', 'tapo-bridge'))
import tapo_bridge  # noqa: E402

from tests.test_cameras_api import CamerasApiBase  # noqa: E402,F401  (sets up the import path and fakes)
from modules import camera_alarm  # noqa: E402


REFUSED = Exception('Error: Invalid login credentials, Response: {"error_code": -40209}')
UNSUPPORTED = Exception('Error: Unsupported method, Response: {"error_code": -40106}')


class FakeTapo:
    """Records pytapo calls; named camera methods go through executeFunction.

    fails maps a method name (pytapo's or the camera's) to the error it raises;
    'named X' fails only the camera method X sent through executeFunction.
    """

    def __init__(self, config=None, fails=None):
        self.config = config
        self.fails = fails or {}
        self.calls = []

    def _do(self, name, args, kwargs, named=False):
        self.calls.append((name, args, kwargs))
        error = self.fails.get('named ' + name) if named else None
        error = error or self.fails.get(name)
        if error:
            raise error
        return self.config if name in ('getAlarmConfig', 'getAlertConfig') else None

    def executeFunction(self, method, params):
        return self._do(method, (params,), {}, named=True)

    def __getattr__(self, name):
        return lambda *args, **kwargs: self._do(name, args, kwargs)

    def names(self):
        return [c[0] for c in self.calls]

    def call(self, name):
        return [c for c in self.calls if c[0] == name]


# what a C210 3.0 (fw 1.4.1) answers to getAlertConfig: no list of durations
ALERT_CONFIG = {'msg_alarm': {'chn1_msg_alarm_info': {'enabled': 'off', 'alarm_mode': ['sound'],
                                                      'alarm_duration': '30'},
                              'capability': {'alarm_duration_support': '1', 'alarm_func': ['sound', 'light']}}}
# older firmware, through pytapo's getAlarmConfig
CONFIG = [{'method': 'getAlarmConfig', 'result': {'enabled': 'off', 'alarm_duration': 10}},
          {'method': 'getSirenTypeList', 'result': {'siren_type_list': ['Alarm'],
                                                    'alarm_duration_list': ['5', '10', '30']}}]
# newer firmware refuses pytapo's generic get / set / do on msg_alarm
NEW_FIRMWARE = {'stopManualAlarm': REFUSED, 'setAlarm': REFUSED, 'getAlarmConfig': REFUSED}
OLD_FIRMWARE = {'getAlertConfig': UNSUPPORTED, 'setAlertConfig': UNSUPPORTED}


def alert_info(call):
    return call[1][0]['msg_alarm']['chn1_msg_alarm_info']


class TapoControllerTest(unittest.TestCase):
    def arm(self, tapo):
        tapo_bridge.TapoController(lambda: tapo).arm()

    def disarm(self, tapo):
        tapo_bridge.TapoController(lambda: tapo).disarm()

    # ---------------- newer firmware: named alert methods ----------------
    def test_arm_turns_on_detection_and_the_sound_alarm(self):
        tapo = FakeTapo(ALERT_CONFIG, NEW_FIRMWARE)
        self.arm(tapo)
        self.assertIn(('setMotionDetection', (True,), {}), tapo.calls)
        self.assertIn(('setPersonDetection', (True,), {}), tapo.calls)
        info = alert_info(tapo.call('setAlertConfig')[0])
        self.assertEqual(info['enabled'], 'on')
        self.assertEqual(info['alarm_mode'], ['sound'])
        self.assertNotIn('alarm_duration', info)  # the camera offers no list: keep its own
        self.assertEqual(set(info), {'enabled', 'alarm_mode'})  # only keys the camera reports
        self.assertNotIn('setAlarm', tapo.names())

    def test_disarm_turns_the_alarm_off_first_then_detection(self):
        tapo = FakeTapo(ALERT_CONFIG, NEW_FIRMWARE)
        self.disarm(tapo)  # the refused manual siren stop is no error
        self.assertEqual(tapo.names()[0], 'setAlertConfig')
        self.assertEqual(alert_info(tapo.calls[0]), {'enabled': 'off'})
        self.assertIn(('setMotionDetection', (False,), {}), tapo.calls)
        self.assertIn(('setPersonDetection', (False,), {}), tapo.calls)

    def test_disarm_tries_every_step_even_if_one_fails(self):
        tapo = FakeTapo(ALERT_CONFIG, dict(NEW_FIRMWARE, setAlertConfig=ConnectionError('x')))
        with self.assertRaises(ConnectionError):
            self.disarm(tapo)
        self.assertIn('setMotionDetection', tapo.names())
        self.assertIn('setPersonDetection', tapo.names())

    def test_disarm_stops_after_refused_login(self):
        # every further step would log in again and count as another refusal
        tapo = FakeTapo(ALERT_CONFIG, {'setAlertConfig': Exception('Invalid authentication data')})
        with self.assertRaises(Exception):
            self.disarm(tapo)
        self.assertEqual(tapo.names(), ['setAlertConfig'])

    def test_unreadable_alert_config_still_arms(self):
        tapo = FakeTapo(None, dict(NEW_FIRMWARE, getAlertConfig=REFUSED))
        self.arm(tapo)
        self.assertEqual(alert_info(tapo.call('setAlertConfig')[0])['enabled'], 'on')

    # ---------------- older firmware: pytapo's own calls ----------------
    def test_old_firmware_arms_with_longest_duration(self):
        tapo = FakeTapo(CONFIG, OLD_FIRMWARE)
        self.arm(tapo)
        alarm = tapo.call('setAlarm')[0]
        self.assertEqual(alarm[1], (True,))
        self.assertEqual(alarm[2]['alarmDuration'], 30)
        self.assertTrue(alarm[2]['soundEnabled'])
        self.assertNotIn('stopManualAlarm', tapo.names())

    def test_old_firmware_disarm_silences_the_siren(self):
        tapo = FakeTapo(CONFIG, dict(OLD_FIRMWARE, **{'named stopManualAlarm': UNSUPPORTED}))
        self.disarm(tapo)
        self.assertEqual([c[1] for c in tapo.call('setAlarm')], [(False,)])
        self.assertEqual(tapo.names().count('stopManualAlarm'), 2)  # named, then pytapo's own do-call

    def test_max_duration(self):
        self.assertEqual(tapo_bridge.max_alarm_duration(CONFIG), 30)
        self.assertEqual(tapo_bridge.max_alarm_duration({'msg_alarm': {'alarm_duration_range': {'min': 5, 'max': 60}}}), 60)
        # only the current value is known: keep the camera's own setting
        self.assertIsNone(tapo_bridge.max_alarm_duration({'alarm_duration': 10}))
        self.assertIsNone(tapo_bridge.max_alarm_duration(ALERT_CONFIG))
        self.assertIsNone(tapo_bridge.max_alarm_duration(None))


class BridgeServerTest(unittest.TestCase):
    """The bridge over HTTP, driven by LufiHome's own client."""

    def setUp(self):
        self.logins = []
        self.tapos = []
        self.refuse = False

        def connect(host, password):
            self.logins.append((host, password))
            if self.refuse:
                raise Exception('Invalid authentication data')
            tapo = FakeTapo(ALERT_CONFIG, dict(NEW_FIRMWARE))
            self.tapos.append(tapo)
            return tapo

        self.server = tapo_bridge.make_server(0, tapo_bridge.Bridge(connect))
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        port = self.server.server_address[1]
        patch = mock.patch.object(camera_alarm, 'BRIDGE_URL', f'http://127.0.0.1:{port}')
        patch.start()
        self.addCleanup(patch.stop)

    def controller(self, host='192.168.1.106', password='cloud-secret'):
        return camera_alarm.make_controller(host, password)

    def test_arm_and_disarm_reach_the_camera(self):
        controller = self.controller()
        controller.arm()
        controller.disarm()
        self.assertEqual(self.logins, [('192.168.1.106', 'cloud-secret')])  # one login, kept
        names = self.tapos[0].names()
        self.assertEqual(names.count('setAlertConfig'), 2)
        self.assertIn('setMotionDetection', names)

    def test_new_password_logs_in_again(self):
        self.controller().arm()
        self.controller(password='new-secret').arm()
        self.assertEqual([p for _, p in self.logins], ['cloud-secret', 'new-secret'])

    def test_refused_login_is_an_auth_error(self):
        self.refuse = True
        with self.assertRaises(camera_alarm.LoginRefused) as caught:
            self.controller().arm()
        self.assertTrue(camera_alarm.is_auth_error(caught.exception))

    def test_suspended_tpap_login_is_an_auth_error(self):
        self.assertTrue(tapo_bridge.is_auth_error(Exception('error_code=-40404 pake_share failed')))
        self.assertFalse(tapo_bridge.is_auth_error(REFUSED))  # -40209 on one method is no login problem

    def test_failed_call_is_not_an_auth_error_and_logs_in_again(self):
        self.controller().arm()
        self.tapos[0].setMotionDetection = mock.Mock(side_effect=ConnectionError('camera down'))
        with self.assertRaises(Exception) as caught:
            self.controller().arm()
        self.assertFalse(camera_alarm.is_auth_error(caught.exception))
        self.assertIn('camera down', str(caught.exception))
        self.controller().arm()
        self.assertEqual(len(self.logins), 2)

    def test_bad_request_is_refused(self):
        with self.assertRaises(Exception) as caught:
            self.controller(password='').arm()
        self.assertFalse(camera_alarm.is_auth_error(caught.exception))
        self.assertEqual(self.logins, [])


class BridgeDownTest(unittest.TestCase):
    def test_bridge_that_does_not_answer_is_a_timeout(self):
        import socket
        silent = socket.socket()
        silent.bind(('127.0.0.1', 0))
        silent.listen(1)  # accepts the connection, never answers
        self.addCleanup(silent.close)
        url = f'http://127.0.0.1:{silent.getsockname()[1]}'
        with mock.patch.object(camera_alarm, 'BRIDGE_URL', url),                 mock.patch.object(camera_alarm, 'BRIDGE_TIMEOUT', 0.2):
            with self.assertRaises(TimeoutError):
                camera_alarm.make_controller('192.168.1.106', 'cloud-secret').arm()

    def test_bridge_not_running_is_an_ordinary_error(self):
        with mock.patch.object(camera_alarm, 'BRIDGE_URL', 'http://127.0.0.1:9'):
            with self.assertRaises(Exception) as caught:
                camera_alarm.make_controller('192.168.1.106', 'cloud-secret').arm()
            self.assertFalse(camera_alarm.is_auth_error(caught.exception))
            self.assertIn('bridge', str(caught.exception).lower())


if __name__ == '__main__':
    unittest.main()
