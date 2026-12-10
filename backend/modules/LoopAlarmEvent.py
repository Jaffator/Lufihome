import RPi.GPIO as GPIO
from modules import query, AlarmFunctions, Notification, GarageGate, event_log, snapshots
from web import SocketIO_events
from queue import Queue
from datetime import datetime


GPIO.setwarnings(False)


def alert(sensorID, areaID):
    """Alarm in a zone: siren, alarm log, snapshots, notification.

    By SensorID, not by pin: camera motion sensors (modules/camera_motion)
    have no GPIO pin and call this from their own thread.
    """
    AlarmFunctions.alert = True
    areaName = query.get_AreaName_byID(areaID)[0]['AreaName']
    sensorName = query.get_sensor_name_by_id(sensorID)
    try:
        camera = next((c for c in query.get_Cameras() if c['SensorID'] == sensorID), None)
    except Exception as err:
        print(f'Alarm: cameras not read: {err!r}')
        camera = None
    query.set_Actual_areaStatus(areaID, 'alert')
    eventID = query.set_Alert_Log(sensorID, areaID, camera['CameraID'] if camera else None)
    AlarmFunctions.set_unread_msg('alarm', True)
    SocketIO_events.broadcast_updatedAlarmEvent()
    SocketIO_events.broadcast_updatedAreas()

    def notify(image):  # Web Push (#18) with the first snapshot (#19); opens this alarm
        Notification.alarm(eventID, areaName, sensorName, camera['Name'] if camera else None, image=image)

    snapshots.capture_alarm(eventID, areaID, notify)


def event_alarm_thread():

    def start_securing_all_house():
        # check if house is alread secured
        AlarmFunctions.log_event(
            f"Event primo z funkce startsecuringallhouse: ")
        allsecured = bool
        areas = query.get_Areas()
        for item in areas:
            if item['Status'] == 'secured':
                allsecured = True
            else:
                allsecured = False
        if allsecured == False:
            print('----- Remote pressed: Start arming  -----')
            AlarmFunctions.broadcast_arming_alarm_from_remote()
            AlarmFunctions.arming = True
        else:
            print('----- Already secured  -----')
            AlarmFunctions.arming = False
            AlarmFunctions.confirmBeep('armed')

    def sensor_event_callback(channel):
        GarageGate.gateCheckStatus(channel)
        # ----------------- read and broadcast sensors state -----------------
        # date = datetime.now().strftime(" % H: % M: % S")
        # print(f"----------{channel,date}----------")
        sensors = AlarmFunctions.sensorsGlobal
        for sensor in sensors:
            if sensor['DigitalPin'] == channel:
                # same as AlarmFunctions.get_sensors_state: LOW = active
                # (motion, button pressed, magnet on the sensor)
                sensor['sensorData'] = not GPIO.input(channel)
        AlarmFunctions.sensorsGlobal = sensors
        SocketIO_events.broadcast_sensorState(sensors)

        # ---------------------------------- check if it's alarm event ----------------------------------
        # ----------------- check MAGNET sensors -----------------
        if (GPIO.input(channel) == True) and (query.get_sensor_type_by_pin(channel) == 'magnet'):
            sensorID = query.get_sensorID_by_pin(channel)['SensorID']
            # check if it's alarm sensor
            for areaDef in query.get_AreaDefiniton():
                if areaDef['SensorID'] == sensorID:
                    # if area with event sensor secured that raise ALARM
                    if query.get_AreaStatus_byID(areaDef['AreaID'])[0][0] == 'secured':
                        # trigger alarm
                        alert(sensorID, areaDef['AreaID'])
                        break

        # ----------------- check PIR sensors -----------------
        if (GPIO.input(channel) == False) and (query.get_sensor_type_by_pin(channel) == 'pir' or 'remote alarm ON' or 'remote alarm OFF'):
            sensorID = query.get_sensorID_by_pin(channel)['SensorID']
            # check if it's remote alarm control button
            if query.get_sensor_type_by_pin(channel) == 'remote alarm ON':
                # TEST o detekci samo spousteni alarmu-------------------------------------------
                AlarmFunctions.log_event(f"GPIO signal: {channel}")
                # TEST o detekci samo spousteni alarmu-------------------------------------------
                start_securing_all_house()
            if query.get_sensor_type_by_pin(channel) == 'remote alarm OFF':
                AlarmFunctions.unsecure_all_house(event_log.REMOTE_KEY)
            # check if it's alarm sensor
            for areaDef in query.get_AreaDefiniton():
                if areaDef['SensorID'] == sensorID:
                    # if area with event sensor secured that raise ALARM
                    if query.get_AreaStatus_byID(areaDef['AreaID'])[0][0] == 'secured':
                        # trigger alarm
                        alert(sensorID, areaDef['AreaID'])
                        break

    def init_Alarm():
        AlarmFunctions.get_sensors_state()
        AlarmFunctions.alert = False
        AlarmFunctions.arming = False
        clockwise_arrow = "\u21BB"
        print(f"{clockwise_arrow}"+"  "+"\033[34mInicializing alarm\033[0m")
        GPIO.cleanup()
        GPIO.setmode(GPIO.BCM)
        pin = query.get_Outputs('gate')[0]['DigitalPin']
        print(pin)
        GPIO.setup(pin, GPIO.OUT, initial=GPIO.HIGH)
        GPIO.output(pin, GPIO.HIGH)
        GPIOpins_sensors = query.get_AllSensorsGPIOpin()
        print(GPIOpins_sensors)
        for sensor in GPIOpins_sensors:
            GPIO.setup(sensor['DigitalPin'], GPIO.IN,
                       pull_up_down=GPIO.PUD_UP)
        for sensor in GPIOpins_sensors:
            GPIO.add_event_detect(
                sensor['DigitalPin'], GPIO.BOTH, callback=sensor_event_callback, bouncetime=200)
        try:
            GarageGate.refresh_gate_state()
        except Exception as err:  # gate sensors not configured yet
            print(f'Gate state not refreshed: {err}')
        check_mark = "\033[32m✔️\033[0m"
        print(f'{check_mark}'+'   ' +
              '\033[32mAlarm successfully initialized\033[0m')

    init_Alarm()

    while True:
        message = AlarmFunctions.queue.get()
        if message == 'reinit_alarm':
            init_Alarm()
