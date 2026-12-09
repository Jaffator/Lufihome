import { createStore } from "vuex";
import temp from "./modules/temp";
import alarm from "./modules/alarm";
import sensors from "./modules/sensors";
import auth from "./modules/auth";
import events from "./modules/events";
import cameras from "./modules/cameras";
import socketPlugin from "@/plugins/socketToStore";

export default createStore({
  plugins: [socketPlugin()],
  modules: {
    alarm,
    sensors,
    auth,
    events,
    temp,
    cameras,
  },
});
