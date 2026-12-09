// PROTOTYPE — throwaway (Wayfinder #9, kamera v UI). Lives only on branch prototype/camera-ui.
// When the dev build is opened with ?variant=…, every axios call is answered here with fake
// data, so the Dashboard renders without the Pi backend and without logging in.
import axios from "axios";
import store from "../store";

export const isPrototype = process.env.NODE_ENV !== "production" && new URLSearchParams(window.location.search).has("variant");

const fake = {
  "/auth/checktoken": { msg: "ok" },
  "/getSetting": [
    { Name: "AlarmState", Value: "disarm" },
    { Name: "Nightmode", Value: 0 },
    { Name: "AllHouse", Value: 0 },
    { Name: "GateSensorUp", Value: 1 },
    { Name: "GateSensorDown", Value: 2 },
    { Name: "GateState", Value: "Close" },
  ],
  "/getAreas": [
    { AreaID: 1, AreaName: "Dům", Status: "unsecured", Switch: false },
    { AreaID: 2, AreaName: "Garáž", Status: "secured", Switch: true },
    { AreaID: 3, AreaName: "Zahrada", Status: "unsecured", Switch: false },
  ],
  "/getAlarmSetting": { armtime: 30 },
  "/getSensorsState": [
    { SensorID: 1, Name: "Vrata nahoře", Type: "door", sensorData: false },
    { SensorID: 2, Name: "Vrata dole", Type: "door", sensorData: true },
    { SensorID: 3, Name: "Chodba PIR", Type: "pir", sensorData: false },
    { SensorID: 4, Name: "Garáž (kamera)", Type: "camera", sensorData: false },
  ],
  "/getTempSensors": [],
  "/getTempData": [],
  "/getTempGraph": {},
  "/system/getUnreadAlarmMsg": [],
};

if (isPrototype) {
  localStorage.setItem("user", JSON.stringify({ username: "prototyp", role: "admin" }));
  axios.defaults.adapter = async (config) => {
    const path = "/" + config.url.replace(/^\/+/, "");
    return { data: fake[path] ?? true, status: 200, statusText: "OK", headers: {}, config };
  };
  store.commit("auth/changeLoggedStatus", true);
}
