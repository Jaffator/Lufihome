import axios from "axios";

// Cameras for the Dashboard carousel:
// [{CameraID, Name, StreamID, online, offlineSince, lastMotion, guarding, manual, guardFailed}].
// Reloaded on socket broadcast_cameras: Setting changed a camera, a camera
// moved (lastMotion) or went offline / online.
export default {
  namespaced: true,
  state: {
    list: [],
    loaded: false,
  },
  mutations: {
    setList(state, list) {
      state.list = list;
      state.loaded = true;
    },
  },
  actions: {
    async fetch({ commit }) {
      try {
        const response = await axios.get("/cameras");
        commit("setList", response.data);
      } catch (error) {
        console.error("cameras/fetch failed", error);
      }
    },
  },
};
