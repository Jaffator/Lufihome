"""LufiHome's own siren when no 'siren' output is set up in Setting.

Seen on the Pi (2026-12-10): with no siren in Outputs every disarm answered
500 and the siren thread died at the first alarm. Without a siren there is
simply nothing to sound. Reuses the fakes of test_cameras_api; the real
AlarmFunctions and LoopAlarmSireneSound are loaded on their own.
Run from backend/: python -m unittest tests.test_siren
"""
import importlib.util
import os
import unittest
from unittest import mock

from tests.test_cameras_api import BACKEND, DB, CamerasApiBase, SocketIO_events, _query


def _load(name):
    spec = importlib.util.spec_from_file_location(name + '_under_test', os.path.join(BACKEND, 'modules', name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


AlarmFunctions = _load('AlarmFunctions')
LoopAlarmSireneSound = _load('LoopAlarmSireneSound')


class SirenTest(CamerasApiBase):
    def setUp(self):
        super().setUp()
        DB['outputs'] = []
        _query.get_Outputs = lambda name: [o for o in DB['outputs'] if o['Name'] == name]
        _query.set_Setting = lambda name, value: DB['settings'].__setitem__(name, value)
        _query.get_allSetting = lambda: []
        DB['settings']['AlertTime'] = '3'
        for name in ('broadcast_setting', 'broadcast_houseall', 'broadcast_updatedAreas'):
            p = mock.patch.object(SocketIO_events, name, create=True)
            p.start()
            self.addCleanup(p.stop)
        self.gpio = mock.MagicMock()
        for module in (AlarmFunctions, LoopAlarmSireneSound):
            p = mock.patch.object(module, 'GPIO', self.gpio)
            p.start()
            self.addCleanup(p.stop)
        for p in (mock.patch.object(AlarmFunctions.time, 'sleep'), mock.patch.object(LoopAlarmSireneSound.time, 'sleep'),
                  mock.patch.object(LoopAlarmSireneSound, 'AlarmFunctions', AlarmFunctions)):
            p.start()
            self.addCleanup(p.stop)

    def test_no_siren_output(self):
        self.assertIsNone(AlarmFunctions.sireneOutput())

    def test_disarm_without_siren_works(self):
        DB['areas'][3]['Status'] = 'alert'
        AlarmFunctions.unsecure_all_house()  # used to raise UnboundLocalError
        self.assertEqual(DB['areas'][3]['Status'], 'unsecured')
        self.gpio.output.assert_not_called()

    def test_alarm_without_siren_does_not_kill_the_siren_thread(self):
        LoopAlarmSireneSound.AlarmFunctions.alert = True
        LoopAlarmSireneSound.alert_sirene()  # used to raise
        self.assertFalse(LoopAlarmSireneSound.AlarmFunctions.alert)

    def test_siren_still_beeps_when_set_up(self):
        DB['outputs'] = [{'Name': 'siren', 'DigitalPin': 23}]
        self.assertEqual(AlarmFunctions.sireneOutput(), 23)
        AlarmFunctions.confirmBeep('disarmed')
        self.gpio.output.assert_any_call(23, self.gpio.LOW)


if __name__ == '__main__':
    unittest.main()
