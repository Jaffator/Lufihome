
from gevent import monkey  # nopep8
monkey.patch_all()  # nopep8
from modules import LoopAlarmEvent, LoopAlarmSireneSound, LoopReadTemperature, cameras, camera_alarm, camera_motion, snapshots
from web import create_app, SocketIO_events
import time
import RPi.GPIO as GPIO
from flask_restful import Api, Resource
from flask_cors import CORS
from threading import Thread
from flask import jsonify
from modules import LoopAlarmArmBeep

# @werkzeug.serving.run_with_reloader
# def runServer():
#     ws = WSGIServer(("192.168.0.107", 5000), app)
#     ws.serve_forever()
# runServer()

def start_thread4():
    t4 = Thread(target=LoopReadTemperature.read_temp)
    t4.daemon = True
    t4.start()


def start_thread3():
    t3 = Thread(target=LoopAlarmSireneSound.alert_beep_thread)
    t3.daemon = True
    t3.start()


def start_thread2():
    t2 = Thread(target=LoopAlarmArmBeep.arming_beep_thread)
    t2.daemon = True
    t2.start()


def start_thread5():
    # registers the cameras in go2rtc now and whenever go2rtc lost them
    t5 = Thread(target=cameras.stream_loop)
    t5.daemon = True
    t5.start()


def start_thread6():
    # turns the cameras' own alarm on/off with their zones (through the Tapo bridge)
    t6 = Thread(target=camera_alarm.alarm_loop)
    t6.daemon = True
    t6.start()


def start_thread7():
    # camera motion (ONVIF) as alarm, camera offline warnings
    t7 = Thread(target=camera_motion.motion_loop)
    t7.daemon = True
    t7.start()


def start_thread8():
    # deletes alarm snapshots past retention, or the oldest when the disk is nearly full (#19)
    t8 = Thread(target=snapshots.cleanup_loop)
    t8.daemon = True
    t8.start()


def start_thread1():
    t1 = Thread(target=LoopAlarmEvent.event_alarm_thread)
    t1.daemon = True
    t1.start()


# if __name__ == '__main__':
app = create_app()


start_thread1()
start_thread2()
start_thread3()
start_thread4()
start_thread5()
start_thread6()
start_thread7()
start_thread8()
