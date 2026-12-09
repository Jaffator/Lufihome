"""Camera alarm driven by zones and the manual switch (issue #16).

Reuses the in-memory DB and fakes of test_cameras_api; pytapo is replaced by a
fake controller, so no camera is needed.
Run from backend/: python -m unittest tests.test_camera_alarm
"""
import unittest
from unittest import mock

from tests.test_cameras_api import DB, CamerasApiBase, SocketIO_events

from modules import camera_alarm  # noqa: E402


class FakeController:
    """Records what LufiHome asked the camera to do."""

    def __init__(self, log, fail):
        self.log = log
        self.fail = fail

    def arm(self):
        self._maybe_fail()
        self.log.append('arm')

    def disarm(self):
        self._maybe_fail()
        self.log.append('disarm')

    def _maybe_fail(self):
        failure = self.fail()
        if failure == 'auth':
            self.log.append('login refused')
            raise Exception('Invalid authentication data')
        if failure:
            raise ConnectionError('camera down')


class CameraAlarmTest(CamerasApiBase):
    def setUp(self):
        super().setUp()
        self.calls = []
        self.down = False
        made = []

        def factory(host, cloud_password):
            made.append((host, cloud_password))
            return FakeController(self.calls, lambda: self.down)

        self.made = made
        for p in (mock.patch.object(camera_alarm, 'make_controller', factory),
                  mock.patch.object(camera_alarm, '_run', lambda fn: fn()),
                  mock.patch.object(camera_alarm, 'request_sync'),
                  mock.patch.object(SocketIO_events, 'broadcast_updatedAreas')):
            p.start()
            self.addCleanup(p.stop)
        camera_alarm.reset()
        self.post('/api/cameras/tapoAccount', {'Password': 'cloud-secret'})

    # ---------------- helpers ----------------
    def secure(self, *areaIDs, on=True):
        body = [{'AreaID': a, 'AreaName': DB['areas'][a]['AreaName'], 'Switch': on} for a in areaIDs]
        r = self.post('/api/updateAreas', body)
        self.assertTrue(r.get_json()['errorstatus'], r.get_json())

    def unsecure(self, *areaIDs):
        self.secure(*areaIDs, on=False)

    def state(self, cid):
        return {c['CameraID']: c for c in self.get('/api/cameras').get_json()}[cid]

    def guard(self, cid, on):
        return self.post('/api/cameras/guard', {'CameraID': cid, 'Guard': on})

    # ---------------- zone drives the camera ----------------
    def test_camera_in_unsecured_zone_has_detection_off(self):
        cid = self.add()
        camera_alarm.reconcile()
        self.assertEqual(self.calls, ['disarm'])
        self.assertFalse(self.state(cid)['guarding'])

    def test_securing_the_zone_arms_the_camera(self):
        cid = self.add()
        camera_alarm.reconcile()
        self.secure(3)
        camera_alarm.reconcile()
        self.assertEqual(self.calls, ['disarm', 'arm'])
        self.assertEqual(self.state(cid)['guarding'], True)
        self.assertEqual(self.state(cid)['manual'], False)
        self.assertEqual(self.made[-1], ('192.168.0.50', 'cloud-secret'))

    def test_unsecuring_the_zone_disarms_the_camera(self):
        self.add()
        self.secure(3)
        camera_alarm.reconcile()
        self.unsecure(3)
        camera_alarm.reconcile()
        self.assertEqual(self.calls, ['arm', 'disarm'])

    def test_zone_change_wakes_the_alarm_worker(self):
        self.add()
        camera_alarm.request_sync.reset_mock()
        self.secure(3)
        camera_alarm.request_sync.assert_called()
        SocketIO_events.broadcast_cameras.assert_called()

    def test_camera_in_other_zone_is_not_armed(self):
        cid = self.add()
        self.secure(1)
        camera_alarm.reconcile()
        self.assertEqual(self.calls, ['disarm'])
        self.assertFalse(self.state(cid)['guarding'])

    def test_alert_keeps_the_camera_armed(self):
        cid = self.add()
        self.secure(3)
        camera_alarm.reconcile()
        DB['areas'][3]['Status'] = 'alert'
        camera_alarm.reconcile()
        self.assertEqual(self.calls, ['arm'])
        self.assertTrue(self.state(cid)['guarding'])

    def test_unchanged_state_is_not_sent_again(self):
        self.add()
        camera_alarm.reconcile()
        camera_alarm.reconcile()
        self.assertEqual(self.calls, ['disarm'])

    # ---------------- manual switch ----------------
    def test_manual_switch_arms_camera_in_unsecured_zone_and_is_logged(self):
        cid = self.add()
        r = self.guard(cid, True)
        self.assertEqual(r.status_code, 200, r.get_json())
        camera_alarm.reconcile()
        self.assertEqual(self.calls, ['arm'])
        self.assertEqual(DB['cameras'][cid]['ManualOverride'], 1)
        self.assertEqual(self.state(cid)['guarding'], True)
        self.assertEqual(self.state(cid)['manual'], True)
        self.assertEqual(DB['camera_log'], [(cid, 'jarda', 'on')])
        SocketIO_events.broadcast_cameras.assert_called()

    def test_manual_off_in_secured_zone(self):
        cid = self.add()
        self.secure(3)
        self.guard(cid, False)
        camera_alarm.reconcile()
        self.assertEqual(self.calls, ['disarm'])
        self.assertEqual(self.state(cid)['guarding'], False)
        self.assertEqual(self.state(cid)['manual'], True)
        self.assertEqual(DB['camera_log'], [(cid, 'jarda', 'off')])

    def test_manual_switch_lasts_until_the_zone_is_secured_or_unsecured(self):
        cid = self.add()
        self.guard(cid, True)
        self.secure(1)  # other zone: no change
        self.assertEqual(DB['cameras'][cid]['ManualOverride'], 1)
        DB['areas'][3]['Status'] = 'secured'  # (as if secured, then alert)
        before = camera_alarm.area_statuses()
        DB['areas'][3]['Status'] = 'alert'
        camera_alarm.zones_changed(before)  # alert does not reset it
        self.assertEqual(DB['cameras'][cid]['ManualOverride'], 1)
        self.unsecure(3)  # disarm resets it
        self.assertIsNone(DB['cameras'][cid]['ManualOverride'])
        self.assertFalse(self.state(cid)['manual'])

    def test_securing_resets_manual_off(self):
        cid = self.add()
        self.guard(cid, False)
        self.secure(3)
        self.assertIsNone(DB['cameras'][cid]['ManualOverride'])
        self.assertTrue(self.state(cid)['guarding'])

    def test_securing_all_house_from_remote_resets_manual_switch(self):
        cid = self.add()
        self.guard(cid, False)
        before = camera_alarm.area_statuses()
        for area in DB['areas'].values():
            area['Status'] = 'secured'
        camera_alarm.zones_changed(before)
        self.assertIsNone(DB['cameras'][cid]['ManualOverride'])

    def test_guard_needs_login_and_existing_camera(self):
        self.assertEqual(self.client.post('/api/cameras/guard', json={'CameraID': 1, 'Guard': True}).status_code, 401)
        self.assertEqual(self.guard(999, True).status_code, 400)
        cid = self.add()
        self.assertEqual(self.guard(cid, 'yes').status_code, 400)

    # ---------------- failures never take LufiHome down ----------------
    def test_camera_down_is_retried_and_reported(self):
        cid = self.add()
        self.secure(3)
        self.down = True
        camera_alarm.reconcile()  # does not raise
        self.assertEqual(self.calls, [])
        self.assertTrue(self.state(cid)['guardFailed'])
        self.down = False
        camera_alarm.reconcile()
        self.assertEqual(self.calls, ['arm'])
        self.assertFalse(self.state(cid)['guardFailed'])

    def test_refused_login_waits_before_trying_again(self):
        # Tapo cameras suspend logins after a few refused ones; retrying every
        # minute would keep the camera suspended (seen on the Pi, -40404).
        cid = self.add()
        self.secure(3)
        self.down = 'auth'
        clock = [1000.0]
        with mock.patch.object(camera_alarm.time, 'monotonic', lambda: clock[0]):
            camera_alarm.reconcile()
            camera_alarm.reconcile()
            self.assertEqual(self.calls, ['login refused'])
            self.assertTrue(self.state(cid)['guardFailed'])
            self.down = False
            clock[0] += camera_alarm.AUTH_RETRY_SECONDS + 1
            camera_alarm.reconcile()
        self.assertEqual(self.calls, ['login refused', 'arm'])
        self.assertFalse(self.state(cid)['guardFailed'])

    def test_new_tapo_password_is_tried_at_once_after_refused_login(self):
        self.add()
        self.secure(3)
        self.down = 'auth'
        camera_alarm.reconcile()
        self.down = False
        self.post('/api/cameras/tapoAccount', {'Password': 'fixed-secret'})
        camera_alarm.reconcile()
        self.assertEqual(self.calls, ['login refused', 'arm'])

    def test_controller_that_cannot_be_made_does_not_raise(self):
        self.add()
        with mock.patch.object(camera_alarm, 'make_controller', side_effect=ImportError('no pytapo')):
            camera_alarm.reconcile()
        self.assertEqual(self.calls, [])

    def test_without_tapo_password_nothing_is_sent(self):
        cid = self.add()
        DB['settings']['TapoCloudPassword'] = ''
        camera_alarm.reconcile()
        self.assertEqual(self.calls, [])
        self.assertTrue(self.state(cid)['guardFailed'])

    def test_unknown_snapshot_keeps_manual_switches(self):
        cid = self.add()
        self.guard(cid, False)
        DB['areas'][3]['Status'] = 'secured'
        camera_alarm.zones_changed(None)
        self.assertEqual(DB['cameras'][cid]['ManualOverride'], 0)

    def test_zone_hook_survives_db_error(self):
        with mock.patch.object(camera_alarm.query, 'get_Areas', side_effect=RuntimeError('db')):
            camera_alarm.zones_changed({3: 'unsecured'})  # does not raise


class FakeTapo:
    def __init__(self, config):
        self.config = config
        self.calls = []

    def __getattr__(self, name):
        def call(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            return self.config if name == 'getAlarmConfig' else None
        return call


class TapoControllerTest(unittest.TestCase):
    CONFIG = [{'method': 'getAlarmConfig', 'result': {'enabled': 'off', 'alarm_duration': 10}},
              {'method': 'getSirenTypeList', 'result': {'siren_type_list': ['Alarm'],
                                                        'alarm_duration_list': ['5', '10', '30']}}]

    def test_arm_turns_on_detection_and_alarm_with_longest_duration(self):
        tapo = FakeTapo(self.CONFIG)
        camera_alarm.TapoController(lambda: tapo).arm()
        names = [c[0] for c in tapo.calls]
        self.assertIn(('setMotionDetection', (True,), {}), tapo.calls)
        self.assertIn(('setPersonDetection', (True,), {}), tapo.calls)
        alarm = [c for c in tapo.calls if c[0] == 'setAlarm'][0]
        self.assertEqual(alarm[1], (True,))
        self.assertEqual(alarm[2]['alarmDuration'], 30)
        self.assertTrue(alarm[2]['soundEnabled'])
        self.assertNotIn('stopManualAlarm', names)

    def test_disarm_turns_everything_off_and_silences_the_siren(self):
        tapo = FakeTapo(self.CONFIG)
        camera_alarm.TapoController(lambda: tapo).disarm()
        self.assertIn(('setMotionDetection', (False,), {}), tapo.calls)
        self.assertIn(('setPersonDetection', (False,), {}), tapo.calls)
        self.assertEqual([c[1] for c in tapo.calls if c[0] == 'setAlarm'], [(False,)])
        self.assertIn('stopManualAlarm', [c[0] for c in tapo.calls])

    def test_disarm_silences_the_siren_even_if_another_step_fails(self):
        tapo = FakeTapo(self.CONFIG)
        tapo.setAlarm = mock.Mock(side_effect=ConnectionError('x'))
        with self.assertRaises(ConnectionError):
            camera_alarm.TapoController(lambda: tapo).disarm()
        names = [c[0] for c in tapo.calls]
        self.assertEqual(names[0], 'stopManualAlarm')
        self.assertIn('setMotionDetection', names)

    def test_disarm_stops_after_refused_login(self):
        # every further step would log in again and count as another refusal
        tapo = FakeTapo(self.CONFIG)
        tapo.stopManualAlarm = mock.Mock(side_effect=Exception('Invalid authentication data'))
        with self.assertRaises(Exception):
            camera_alarm.TapoController(lambda: tapo).disarm()
        self.assertEqual(tapo.calls, [])

    def test_hung_camera_becomes_an_ordinary_error(self):
        import time
        with mock.patch.object(camera_alarm, 'CALL_TIMEOUT', 0.05):
            with self.assertRaises(TimeoutError):
                camera_alarm._run(lambda: time.sleep(0.5))

    def test_max_duration(self):
        self.assertEqual(camera_alarm.max_alarm_duration(self.CONFIG), 30)
        self.assertEqual(camera_alarm.max_alarm_duration({'msg_alarm': {'alarm_duration_range': {'min': 5, 'max': 60}}}), 60)
        # only the current value is known: keep the camera's own setting
        self.assertIsNone(camera_alarm.max_alarm_duration({'alarm_duration': 10}))
        self.assertIsNone(camera_alarm.max_alarm_duration(None))


if __name__ == '__main__':
    unittest.main()
