"""Gate state tests. Run from backend/: python -m unittest discover tests"""
import sys
import types
import unittest
from unittest import mock

# GarageGate imports hardware, the DB and Socket.IO at module level: stub them.
_gpio = types.ModuleType('RPi.GPIO')
_gpio.LOW, _gpio.HIGH = 0, 1
_rpi = types.ModuleType('RPi')
_rpi.GPIO = _gpio
sys.modules.setdefault('RPi', _rpi)
sys.modules.setdefault('RPi.GPIO', _gpio)
_query = types.ModuleType('modules.query')
_socket = types.ModuleType('web.SocketIO_events')
_web = types.ModuleType('web')
_web.SocketIO_events = _socket
sys.modules['modules.query'] = _query
sys.modules['web'] = _web
sys.modules['web.SocketIO_events'] = _socket

from modules import GarageGate  # noqa: E402
from modules.GarageGate import compute_gate_state  # noqa: E402

UP_PIN, DOWN_PIN = 20, 21


class ComputeGateStateTest(unittest.TestCase):
    def test_magnet_on_down_sensor_is_close_whatever_came_before(self):
        for previous in ('Open', 'Opening', 'Closing', 'Close', None):
            self.assertEqual(compute_gate_state(False, True, previous), 'Close')

    def test_magnet_on_up_sensor_is_open_whatever_came_before(self):
        for previous in ('Open', 'Opening', 'Closing', 'Close', None):
            self.assertEqual(compute_gate_state(True, False, previous), 'Open')

    def test_leaving_down_sensor_is_opening(self):
        self.assertEqual(compute_gate_state(False, False, 'Close'), 'Opening')
        self.assertEqual(compute_gate_state(False, False, 'Opening'), 'Opening')

    def test_leaving_up_sensor_is_closing(self):
        self.assertEqual(compute_gate_state(False, False, 'Open'), 'Closing')
        self.assertEqual(compute_gate_state(False, False, 'Closing'), 'Closing')


class RefreshGateStateTest(unittest.TestCase):
    """Reported bug: gate is down (magnet on the lower sensor), upper sensor
    glitches, and the app showed 'Closing'."""

    def setUp(self):
        self.stored = {'GateSensorUp': '1', 'GateSensorDown': '2', 'GateState': 'Close'}
        self.levels = {}  # pin -> GPIO level; 0 (LOW) = magnet on the sensor
        _query.get_Setting = lambda name: [{'Name': name, 'Value': self.stored[name]}]
        _query.set_Setting = lambda name, value: self.stored.__setitem__(name, value)
        _query.get_pin_by_sensorID = lambda sid: {1: UP_PIN, 2: DOWN_PIN}[int(sid)]
        _query.get_sensorID_by_pin = lambda pin: {'SensorID': {UP_PIN: 1, DOWN_PIN: 2}[pin]}
        _gpio.input = lambda pin: self.levels[pin]
        self.broadcast = mock.Mock()
        _socket.broadcast_gateState = self.broadcast

    def test_glitch_on_upper_sensor_keeps_close(self):
        self.levels = {UP_PIN: 1, DOWN_PIN: 0}
        with mock.patch.object(GarageGate.time, 'sleep'):
            GarageGate.gateCheckStatus(UP_PIN)
        self.assertEqual(self.stored['GateState'], 'Close')
        self.broadcast.assert_called_with('Close')

    def test_stale_closing_is_corrected_on_refresh(self):
        self.stored['GateState'] = 'Closing'
        self.levels = {UP_PIN: 1, DOWN_PIN: 0}
        self.assertEqual(GarageGate.refresh_gate_state(), 'Close')
        self.assertEqual(self.stored['GateState'], 'Close')

    def test_gate_closing_then_reaching_bottom(self):
        self.stored['GateState'] = 'Open'
        with mock.patch.object(GarageGate.time, 'sleep'):
            self.levels = {UP_PIN: 1, DOWN_PIN: 1}
            GarageGate.gateCheckStatus(UP_PIN)
            self.assertEqual(self.stored['GateState'], 'Closing')
            self.levels = {UP_PIN: 1, DOWN_PIN: 0}
            GarageGate.gateCheckStatus(DOWN_PIN)
        self.assertEqual(self.stored['GateState'], 'Close')

    def test_other_sensors_are_ignored(self):
        _query.get_sensorID_by_pin = lambda pin: {'SensorID': 99}
        with mock.patch.object(GarageGate.time, 'sleep'):
            GarageGate.gateCheckStatus(5)
        self.broadcast.assert_not_called()


if __name__ == '__main__':
    unittest.main()
