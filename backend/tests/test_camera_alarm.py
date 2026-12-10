"""Camera alarm driven by zones and the manual switch (issue #16).

Reuses the in-memory DB and fakes of test_cameras_api; the Tapo bridge is replaced by a
fake controller, so no camera is needed.
Run from backend/: python -m unittest tests.test_camera_alarm
"""
import unittest
from unittest import mock

from tests.test_cameras_api import DB, CamerasApiBase, SocketIO_events, events

from modules import Notification, camera_alarm  # noqa: E402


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
        Notification.reset_mock()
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
        self.assertEqual(events(), [('camera_guard', 'Garáž', cid, 'jarda', 'on')])
        SocketIO_events.broadcast_cameras.assert_called()

    def test_manual_off_in_secured_zone(self):
        cid = self.add()
        self.secure(3)
        self.guard(cid, False)
        camera_alarm.reconcile()
        self.assertEqual(self.calls, ['disarm'])
        self.assertEqual(self.state(cid)['guarding'], False)
        self.assertEqual(self.state(cid)['manual'], True)
        self.assertEqual(events('camera_guard'), [('camera_guard', 'Garáž', cid, 'jarda', 'off')])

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

    # ---------------- notifications (#18) ----------------
    def test_manual_switch_sends_info(self):
        cid = self.add()
        self.guard(cid, True)
        Notification.camera_guard.assert_called_once_with('Garáž', True)
        self.guard(cid, False)
        Notification.camera_guard.assert_called_with('Garáž', False)

    def test_securing_zones_sends_armed_info(self):
        self.secure(3)
        Notification.zones_changed.assert_called_once_with({1: 'unsecured', 2: 'unsecured', 3: 'unsecured'})

    def test_camera_alarm_that_cannot_be_armed_is_an_arming_failure_once(self):
        self.add()
        self.secure(3)
        self.down = True
        camera_alarm.reconcile()
        camera_alarm.reconcile()
        Notification.arm_failed.assert_called_once()
        self.assertIn('Garáž', Notification.arm_failed.call_args[0][0])
        self.down = False
        camera_alarm.reconcile()  # works again
        self.unsecure(3)
        camera_alarm.reconcile()
        self.secure(3)
        self.down = True
        camera_alarm.reconcile()  # fails again: a new failure
        self.assertEqual(Notification.arm_failed.call_count, 2)

    def test_camera_switched_on_by_hand_that_fails_is_no_arming_failure(self):
        cid = self.add()
        self.down = True
        self.guard(cid, True)
        camera_alarm.reconcile()
        Notification.arm_failed.assert_not_called()
        self.assertTrue(self.state(cid)['guardFailed'])

    def test_failed_disarm_is_no_arming_failure(self):
        self.add()
        self.down = True
        camera_alarm.reconcile()
        Notification.arm_failed.assert_not_called()

    def test_missing_tapo_password_when_camera_should_guard_is_an_arming_failure(self):
        self.add()
        DB['settings']['TapoCloudPassword'] = ''
        self.secure(3)
        camera_alarm.reconcile()
        camera_alarm.reconcile()
        Notification.arm_failed.assert_called_once()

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
        with mock.patch.object(camera_alarm, 'make_controller', side_effect=RuntimeError('broken')):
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


class RunTest(unittest.TestCase):
    def test_hung_camera_becomes_an_ordinary_error(self):
        import time
        with mock.patch.object(camera_alarm, 'CALL_TIMEOUT', 0.05):
            with self.assertRaises(TimeoutError):
                camera_alarm._run(lambda: time.sleep(0.5))


if __name__ == '__main__':
    unittest.main()
