"""Camera motion as a LufiHome alarm and camera offline warnings (issue #17).

Reuses the in-memory DB and fakes of test_cameras_api; LoopAlarmEvent and
Notification are mocks there, the camera's ONVIF pull point is a script.
Run from backend/: python -m unittest tests.test_camera_motion
"""
import unittest
from datetime import datetime
from unittest import mock

from tests.test_cameras_api import DB, CamerasApiBase, SocketIO_events

from modules import LoopAlarmEvent, Notification, camera_motion, onvif_events  # noqa: E402


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class MotionTest(CamerasApiBase):
    def setUp(self):
        super().setUp()
        self.clock = Clock()
        for p in (mock.patch.object(camera_motion.time, 'monotonic', self.clock),
                  mock.patch.object(SocketIO_events, 'broadcast_updatedAreas')):
            p.start()
            self.addCleanup(p.stop)
        camera_motion.reset()
        camera_motion.camera_alarm.reset()
        LoopAlarmEvent.reset_mock()
        Notification.reset_mock()
        self.cid = self.add()  # in zone 3
        self.sensor = DB['cameras'][self.cid]['SensorID']

    def state(self):
        return {c['CameraID']: c for c in self.get('/api/cameras').get_json()}[self.cid]

    # ---------------- motion -> alarm ----------------
    def test_motion_in_secured_zone_raises_the_alarm(self):
        DB['areas'][3]['Status'] = 'secured'
        camera_motion.motion(self.cid)
        LoopAlarmEvent.alert.assert_called_once_with(self.sensor, 3)

    def test_motion_in_unsecured_zone_raises_nothing(self):
        DB['areas'][1]['Status'] = 'secured'  # another zone is secured
        camera_motion.motion(self.cid)
        LoopAlarmEvent.alert.assert_not_called()

    def test_motion_in_zone_already_in_alert_raises_nothing_new(self):
        DB['areas'][3]['Status'] = 'alert'
        camera_motion.motion(self.cid)
        LoopAlarmEvent.alert.assert_not_called()

    def test_camera_switched_off_by_hand_raises_nothing(self):
        DB['areas'][3]['Status'] = 'secured'
        DB['cameras'][self.cid]['ManualOverride'] = 0
        camera_motion.motion(self.cid)
        LoopAlarmEvent.alert.assert_not_called()

    def test_camera_switched_on_by_hand_in_unsecured_zone_raises_nothing(self):
        DB['cameras'][self.cid]['ManualOverride'] = 1
        camera_motion.motion(self.cid)
        LoopAlarmEvent.alert.assert_not_called()

    def test_motion_of_deleted_camera_is_ignored(self):
        self.post('/api/cameras/delete', {'CameraID': self.cid})
        camera_motion.motion(self.cid)
        LoopAlarmEvent.alert.assert_not_called()

    def test_alarm_failure_does_not_raise(self):
        DB['areas'][3]['Status'] = 'secured'
        LoopAlarmEvent.alert.side_effect = RuntimeError('db')
        try:
            camera_motion.motion(self.cid)
        finally:
            LoopAlarmEvent.alert.side_effect = None

    # ---------------- last motion ----------------
    def test_last_motion_is_shown_under_the_picture(self):
        self.assertIsNone(self.state()['lastMotion'])
        camera_motion.motion(self.cid)
        self.assertTrue(self.state()['lastMotion'])
        SocketIO_events.broadcast_cameras.assert_called()

    def test_last_motion_is_written_at_most_every_few_seconds(self):
        camera_motion.motion(self.cid)
        first = DB['cameras'][self.cid]['LastMotion']
        SocketIO_events.broadcast_cameras.reset_mock()
        self.clock.now += 1
        camera_motion.motion(self.cid)
        self.assertIs(DB['cameras'][self.cid]['LastMotion'], first)
        SocketIO_events.broadcast_cameras.assert_not_called()
        self.clock.now += camera_motion.MOTION_REFRESH_SECONDS
        camera_motion.motion(self.cid)
        SocketIO_events.broadcast_cameras.assert_called()

    def test_alarm_is_checked_on_every_motion(self):
        camera_motion.motion(self.cid)
        DB['areas'][3]['Status'] = 'secured'
        self.clock.now += 1
        camera_motion.motion(self.cid)
        LoopAlarmEvent.alert.assert_called_once_with(self.sensor, 3)

    # ---------------- camera in alarm: red blinking frame ----------------
    def test_camera_that_raised_the_alarm_is_in_alarm_until_disarmed(self):
        self.assertFalse(self.state()['alarm'])
        DB['areas'][3]['Status'] = 'secured'
        camera_motion.motion(self.cid)
        DB['areas'][3]['Status'] = 'alert'  # what LoopAlarmEvent.alert (a mock here) does
        self.assertTrue(self.state()['alarm'])
        SocketIO_events.broadcast_cameras.assert_called()
        DB['areas'][3]['Status'] = 'unsecured'  # disarmed
        self.assertFalse(self.state()['alarm'])
        DB['areas'][3]['Status'] = 'alert'  # a later alarm raised by another sensor
        self.assertFalse(self.state()['alarm'])

    def test_alarm_raised_by_another_sensor_is_not_the_cameras(self):
        DB['areas'][3]['Status'] = 'alert'
        camera_motion.motion(self.cid)  # zone already in alert: no new alarm
        self.assertFalse(self.state()['alarm'])

    # ---------------- offline / online ----------------
    def reachable(self, up):
        camera_motion.rtsp_probe.is_reachable.return_value = up

    def check(self, seconds_later=0):
        self.clock.now += seconds_later
        camera_motion.check_online()

    def test_camera_offline_for_two_minutes_is_a_warning(self):
        DB['areas'][3]['Status'] = 'secured'  # the camera guards
        self.reachable(False)
        self.check()
        self.check(60)
        Notification.camera_offline.assert_not_called()
        self.check(61)
        Notification.camera_offline.assert_called_once()
        name, since = Notification.camera_offline.call_args[0]
        self.assertEqual(name, 'Garáž')
        # since = when it went down (121 s ago), shown as "od HH:MM"
        self.assertAlmostEqual((datetime.now() - since).total_seconds(), 121, delta=5)
        self.assertEqual(DB['camera_log'], [(self.cid, camera_motion.LOG_USER, 'offline')])
        LoopAlarmEvent.alert.assert_not_called()  # a warning, not an alarm

    def test_offline_is_reported_once(self):
        DB['areas'][3]['Status'] = 'secured'
        self.reachable(False)
        self.check()
        self.check(130)
        self.check(30)
        self.check(300)
        self.assertEqual(Notification.camera_offline.call_count, 1)

    def test_back_online_is_logged_and_sent(self):
        DB['areas'][3]['Status'] = 'secured'
        self.reachable(False)
        self.check()
        self.check(130)
        self.reachable(True)
        self.check(30)
        self.assertEqual(DB['camera_log'], [(self.cid, camera_motion.LOG_USER, 'offline'),
                                            (self.cid, camera_motion.LOG_USER, 'online')])
        Notification.camera_online.assert_called_once()
        self.assertEqual(Notification.camera_online.call_args[0][0], 'Garáž')

    def test_camera_that_does_not_guard_is_only_logged(self):
        self.reachable(False)
        self.check()
        self.check(130)
        self.reachable(True)
        self.check(30)
        Notification.camera_offline.assert_not_called()  # #8: not guarding = UI and log only
        Notification.camera_online.assert_not_called()
        self.assertEqual(DB['camera_log'], [(self.cid, camera_motion.LOG_USER, 'offline'),
                                            (self.cid, camera_motion.LOG_USER, 'online')])

    def test_back_online_is_sent_when_offline_was_sent(self):
        DB['areas'][3]['Status'] = 'secured'
        self.reachable(False)
        self.check()
        self.check(130)
        DB['areas'][3]['Status'] = 'unsecured'  # disarmed meanwhile
        self.reachable(True)
        self.check(30)
        Notification.camera_offline.assert_called_once()
        Notification.camera_online.assert_called_once()

    def test_short_outage_is_not_reported(self):
        self.reachable(False)
        self.check()
        self.check(90)
        self.reachable(True)
        self.check(30)
        self.reachable(False)
        self.check(30)
        self.check(90)
        Notification.camera_offline.assert_not_called()
        self.assertEqual(DB['camera_log'], [])

    def test_check_survives_errors(self):
        DB['areas'][3]['Status'] = 'secured'
        self.reachable(False)
        self.check()
        Notification.camera_offline.side_effect = RuntimeError('push down')
        try:
            self.check(130)
        finally:
            Notification.camera_offline.side_effect = None
        self.assertEqual(DB['camera_log'], [(self.cid, camera_motion.LOG_USER, 'offline')])


class FakePullPoint:
    """Scripted camera: each pull() returns or raises the next item."""

    def __init__(self, pulls, subscribe_error=None):
        self.pulls = list(pulls)
        self.subscribe_error = subscribe_error
        self.calls = []
        self.address = None

    def subscribe(self):
        self.calls.append('subscribe')
        if self.subscribe_error:
            raise self.subscribe_error
        self.address = 'http://cam/event'

    def pull(self):
        self.calls.append('pull')
        item = self.pulls.pop(0) if self.pulls else []
        if isinstance(item, Exception):
            raise item
        return item

    def renew(self):
        self.calls.append('renew')

    def unsubscribe(self):
        self.calls.append('unsubscribe')
        self.address = None


MOVED = [('tns1:RuleEngine/CellMotionDetector/Motion', {'IsMotion': 'true'})]
STILL = [('tns1:RuleEngine/CellMotionDetector/Motion', {'IsMotion': 'false'})]


class WatcherTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.moves = []

    def watcher(self, camera):
        return camera_motion.Watcher(7, 'Garáž', lambda: camera, self.moves.append, clock=self.clock)

    def test_motion_is_passed_on(self):
        camera = FakePullPoint([[], MOVED, STILL])
        w = self.watcher(camera)
        for _ in range(4):
            self.assertEqual(w.step(), 0)
        self.assertEqual(camera.calls, ['subscribe', 'pull', 'pull', 'pull'])
        self.assertEqual(self.moves, [7])

    def test_lost_pull_point_is_subscribed_again_with_growing_delay(self):
        camera = FakePullPoint([ConnectionError('camera rebooted')])
        w = self.watcher(camera)
        w.step()
        first = w.step()
        self.assertGreater(first, 0)
        self.assertEqual(camera.calls, ['subscribe', 'pull', 'unsubscribe'])
        camera.subscribe_error = ConnectionError('still down')
        second = w.step()
        self.assertGreater(second, first)
        camera.subscribe_error = None
        self.assertEqual(w.step(), 0)  # subscribed again
        self.assertEqual(w.step(), 0)
        self.assertEqual(camera.calls[-2:], ['subscribe', 'pull'])
        camera.pulls = [ConnectionError('again')]
        self.assertEqual(w.step(), first)  # a working subscription resets the delay

    def test_refused_account_waits_longer(self):
        camera = FakePullPoint([], subscribe_error=onvif_events.OnvifAuthError('NotAuthorized'))
        self.assertEqual(self.watcher(camera).step(), camera_motion.AUTH_RETRY_SECONDS)

    def test_subscription_is_renewed_in_time(self):
        camera = FakePullPoint([])
        w = self.watcher(camera)
        w.step()
        w.step()
        self.clock.now += camera_motion.RENEW_SECONDS
        w.step()
        self.assertEqual(camera.calls, ['subscribe', 'pull', 'renew', 'pull'])

    def test_stop_lets_the_watcher_thread_unsubscribe(self):
        camera = FakePullPoint([])
        w = self.watcher(camera)
        w.step()
        w.stop()
        self.assertNotIn('unsubscribe', camera.calls)  # the thread may be in pull(): not from here
        self.assertIsNone(w.step())
        self.assertEqual(camera.calls[-1], 'unsubscribe')


class SuperviseTest(CamerasApiBase):
    def setUp(self):
        super().setUp()
        camera_motion.reset()
        self.started = []
        self.stopped = []
        test = self

        class FakeWatcher:
            def __init__(self, cameraID, name, factory, on_motion, clock=None):
                self.cameraID = cameraID

            def start(self):
                test.started.append(self.cameraID)

            def stop(self):
                test.stopped.append(self.cameraID)

        p = mock.patch.object(camera_motion, 'Watcher', FakeWatcher)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(camera_motion.reset)

    def test_every_camera_gets_one_watcher(self):
        a = self.add()
        b = self.add(Name='Dvůr', Host='192.168.0.51')
        camera_motion.supervise()
        camera_motion.supervise()
        self.assertEqual(sorted(self.started), [a, b])
        self.assertEqual(self.stopped, [])

    def test_changed_camera_is_watched_again(self):
        cid = self.add()
        camera_motion.supervise()
        self.post('/api/cameras/update', {'CameraID': cid, 'Name': 'Garáž', 'Host': '192.168.0.60',
                                          'User': 'tapo', 'Password': '', 'AreaIDs': [3]})
        camera_motion.supervise()
        self.assertEqual(self.started, [cid, cid])
        self.assertEqual(self.stopped, [cid])

    def test_renamed_camera_keeps_its_watcher(self):
        cid = self.add()
        camera_motion.supervise()
        self.post('/api/cameras/update', {'CameraID': cid, 'Name': 'Dvůr', 'Host': '192.168.0.50',
                                          'User': 'tapo', 'Password': '', 'AreaIDs': [1]})
        camera_motion.supervise()
        self.assertEqual(self.started, [cid])

    def test_deleted_camera_is_no_longer_watched(self):
        cid = self.add()
        camera_motion.supervise()
        self.post('/api/cameras/delete', {'CameraID': cid})
        camera_motion.supervise()
        self.assertEqual(self.stopped, [cid])


if __name__ == '__main__':
    unittest.main()
