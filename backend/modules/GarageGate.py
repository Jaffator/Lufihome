import RPi.GPIO as GPIO
import time
from modules import query
from web import SocketIO_events


def apply_gate_switch():
    pin = query.get_Outputs('gate')[0]['DigitalPin']
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(pin, GPIO.OUT, initial=GPIO.HIGH)
    print(pin)
    GPIO.output(pin, GPIO.LOW)
    time.sleep(1)
    GPIO.output(pin, GPIO.HIGH)


def compute_gate_state(up_present: bool, down_present: bool, previous):
    """Gate state from both magnet sensors (True = magnet on the sensor).

    A sensor holding the magnet decides on its own. With both free the gate
    is moving: away from where it last was.
    """
    if down_present and not up_present:
        return 'Close'
    if up_present and not down_present:
        return 'Open'
    if up_present and down_present:  # impossible, wiring fault: keep last state
        return previous
    if previous in ('Close', 'Opening'):
        return 'Opening'
    return 'Closing'


def _gate_sensor_ids():
    up = int(query.get_Setting('GateSensorUp')[0]['Value'])
    down = int(query.get_Setting('GateSensorDown')[0]['Value'])
    return up, down


def _magnet_present(sensorID):
    # inputs have a pull-up: LOW = magnet on the reed sensor
    return GPIO.input(int(query.get_pin_by_sensorID(sensorID))) == GPIO.LOW


def refresh_gate_state():
    """Read both gate sensors now, store and broadcast the state."""
    upID, downID = _gate_sensor_ids()
    previous = query.get_Setting('GateState')[0]['Value']
    state = compute_gate_state(_magnet_present(upID), _magnet_present(downID), previous)
    if state != previous:
        query.set_Setting('GateState', state)
    SocketIO_events.broadcast_gateState(state)
    return state


def gateCheckStatus(channel):
    channelID = int(query.get_sensorID_by_pin(channel)['SensorID'])
    if channelID not in _gate_sensor_ids():
        return
    time.sleep(0.4)  # let the reed contact settle
    refresh_gate_state()
