
import time, datetime
from typing import List
import sys, os
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '/home/jaffator/Home_Security/Flask_Server/Main_App/backend')))
from classes import temperature


config = ['Tuya', 'DHT22']

def read_temp():
    temperature.initialize_sensors(config)
    counterclockwise_arrow = "\U0001F504"
    print(f"{counterclockwise_arrow} start reading temp sensors")
    print(temperature.get_dataStructure_tempSensors())
    while True:
        time.sleep(600)
        tempdata = temperature.read_temps()
        temperature._send_data(tempdata)
