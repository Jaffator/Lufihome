import os
import time
import threading
from modules import query
from tuya_connector import (
    TuyaOpenAPI,
)
import dht11
import RPi.GPIO as GPIO
from abc import ABC, abstractmethod
from cryptography.fernet import Fernet
from typing import List
import time, datetime
from web import SocketIO_events

lock = threading.Lock()  # Zámek pro synchronizaci
_sensor_manager = None
temptype = ['Tuya', 'DHT22']

class SensorError(Exception):
    """Vlastní výjimka pro chyby při čtení ze senzoru."""

    def __init__(self, message, error_code=None):
        super().__init__(message)
        self.message = message
        self.error_code = error_code  # Můžeš přidat kód chyby, pokud je potřeba

    def __str__(self):
        return f"{self.message} (Error code: {self.error_code})" if self.error_code else self.message

# Base Class


class TemperatureSensor(ABC):
    def __init__(self, name, id):
        self.sensor_name = name
        self.id = id
    
    @abstractmethod
    def read_temperature(self):
        raise NotImplementedError("Subclasses must implement this method.")

# DHT22 Temp Sensor Class
class DHT22Sensor(TemperatureSensor):
    def __init__(self, pin: int, name: str, id: int):
        super().__init__(name, id)
        self.pin = pin
        self.sensor = dht11.DHT11(pin)

    def read_temperature(self):
        GPIO.setmode(GPIO.BCM)
        GPIO.setup(self.pin, GPIO.IN)
        count = 0
        while True:
            temp = self.sensor.read()
            if temp.is_valid() and temp.temperature != 0:
                return temp.temperature
            else:
                # temp read error, try again
                count += 1
            if count >= 4:
                # print(f"Error reading DHT22 temp: {self.sensor_name}")
                raise SensorError(f"DHT22 read error {self.sensor_name}")
            time.sleep(0.5)


# Tuya Temp Sensor Class
class TuyaSensor(TemperatureSensor):
    tuya_access_id = None
    tuya_access_key = None

    # Statická metoda naznačuje, že není závislá na konkrétní instanci ani na třídě.
    # Pomocné funkce, které souvisejí s třídou, ale nepotřebují přístup k jejím atributům.
    @staticmethod
    def initialize(tuya_access_id: str, tuya_access_key: str):
        TuyaSensor.tuya_access_id = tuya_access_id
        TuyaSensor.tuya_access_key = tuya_access_key

    def __init__(self, tuya_device_id: str, name: str, id: int):
        super().__init__(name, id)
        self.device_id = tuya_device_id
        self.api_endpoint = "https://openapi.tuyaeu.com"

    def read_temperature(self):
        try:
            openapi = TuyaOpenAPI(self.api_endpoint, self.tuya_access_id, self.tuya_access_key)
            openapi.connect()
            response = openapi.get(f"/v1.0/devices/{self.device_id}")
            if response["result"]["online"] == False:
                raise Exception
            temp = int(response["result"]["status"][0]["value"]) / 10
            print(f"teplota tuya...........{temp}")
            # humi = int(response["result"][1]["value"]) / 10
            # humitemp = {'temp': temp, 'humi': humi}
            return temp
        except Exception as e:
            print(f"Error reading Tuya temp: {self.sensor_name}")
            raise SensorError(f"Tuya read error {self.sensor_name}")


class TempSensorManager:
    def __init__(self):
        # config = ['Tuya', 'DHT22']
        self.listTempSensorObj: List[TemperatureSensor] = [] 

    def write_tempObjList(self, templistopbj: list):
        self.listTempSensorObj = templistopbj

    def read_tempObjList(self) -> List[TemperatureSensor]:
        return self.listTempSensorObj


def initialize_sensors(config: list):
    with lock:
        clockwise_arrow = "\u21BB"
        print(f"{clockwise_arrow}"+"  "+"\033[34mInicializing temp sensors\033[0m")
       
        # key that decrypts the Tuya credentials stored in the database
        cipher = Fernet(os.environ['FERNET_KEY'])
        try:
            temp_sensorList_from_db = []

            # create list of all temp sensors from database
            for type in config:
                temp_sensorList_from_db.extend(query.get_sensor_by_type(type))

            # read tuya access data from database
            access_id = cipher.decrypt(query.get_Setting('TuyaAccess_id')[0]['Value'].encode("utf-8")).decode()
            access_key = cipher.decrypt(query.get_Setting('TuyaAccess_key')[0]['Value'].encode("utf-8")).decode()
            # set tuya ids's to class atributes
            TuyaSensor.initialize(access_id, access_key)

            # type hint for list -> list contain instances of temperaturesensor class
            listTempSensorsObj: List[TemperatureSensor] = []

            # creating instances of temperaturesensor class
            for sensor in temp_sensorList_from_db:
                if sensor['Type'] == 'Tuya':
                    tuyaTemp = TuyaSensor(sensor['DeviceID'], sensor['Name'], sensor['SensorID'])
                    listTempSensorsObj.append(tuyaTemp)
                if sensor['Type'] == 'DHT22':
                    dhtTemp = DHT22Sensor(sensor['DigitalPin'], sensor['Name'], sensor['SensorID'])
                    listTempSensorsObj.append(dhtTemp)

            # create sensor_manager and store into list of temp sensor objects
            global _sensor_manager
            _sensor_manager = TempSensorManager()
            _sensor_manager.write_tempObjList(listTempSensorsObj)
                        
            check_mark = "\033[32m✔️\033[0m"
            print(f'{check_mark}'+'   '+'\033[32mTemp sensors succesfully inicialized\033[0m')
            
        except Exception as e:
            print(f'error init temp sensor {e}')

def _store_temp_db(sensorID, temp):
    query.write_temp(sensorID, temp)

def _send_data(data: dict):
    # send dicitonary via webscoket to frontend
    SocketIO_events.broadcast_temp(data)
    for sensor in data:
        print(sensor)

def get_dataStructure_tempSensors():
    global _sensor_manager
    tempdata = []
    for sensor in _sensor_manager.read_tempObjList():
        tempdict = set_tempData(sensor.id, sensor.sensor_name, sensor.__class__.__name__, None, "loading")
        tempdata.append(tempdict)
    return tempdata

def set_tempData(temp_id, name, type, temp, status):
    tempdict = {
                    "temp_id": temp_id,
                    "name": name,
                    "type": type,
                    "temp": temp,
                    "status": status
                }
    return tempdict

def read_temps():
    global _sensor_manager
    with lock:
        tempdata = []
   
        for sensor in _sensor_manager.read_tempObjList():
            try:
                print(f'---{sensor.sensor_name}')
                tempactual = sensor.read_temperature()
                tempdict = set_tempData(sensor.id, sensor.sensor_name, sensor.__class__.__name__, tempactual, True)
                tempdata.append(tempdict)
                print(f'     actual: {tempactual}')

                # last record doesn't exist yet, so store it before compare
                try:
                    templast = query.get_last_temp(sensor.id)['Temperature']
                except Exception as e:
                    if e.args[0] == 'list index out of range':
                        _store_temp_db(sensor.id, tempactual)
                    # do not execute rest of the code and continue for another temp sensor
                    continue

                print(f'     last: {templast} id: {sensor.id}')

                # compare last record and actual -> store to DB or not, depend on temp difference
                if abs(tempactual - templast) > 0.2:
                    _store_temp_db(sensor.id, tempactual)

            except Exception as e:
                # log error on read temp sensor
                text = str(e) + " " + str(datetime.datetime.now())
                with open("modules/logerror.txt", "a") as file:
                    file.write(text + "\n")

                # set status to false for recognize error on frontend
                tempdict = set_tempData(sensor.id, sensor.sensor_name, sensor.__class__.__name__, None, False)
    
                tempdata.append(tempdict)
        # reading of temp sensor is over, dictionary is fill with data and statutes about temp sensors
        # call function send_data() to send temp dictionary via websocket to frontend
        return tempdata
   