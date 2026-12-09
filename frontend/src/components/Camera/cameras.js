import axios from "axios";

// Hard-coded for now: must match the stream names in deploy/go2rtc/go2rtc.yaml
// and the allowed ?src= values in deploy/nginx/camera-maps.conf.
// Cameras move to the database in the next slice (#15).
export const cameras = [{ id: "garage", name: "Garáž" }];

// go2rtc WebSocket behind nginx: wss://<api host>/api/ws?src=<stream>
export function streamUrl(camera) {
  const api = new URL(axios.defaults.baseURL, window.location.href);
  api.protocol = api.protocol === "https:" ? "wss:" : "ws:";
  return new URL("ws?src=" + encodeURIComponent(camera.id), api).href;
}
