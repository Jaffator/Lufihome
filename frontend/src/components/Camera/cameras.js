import axios from "axios";

// go2rtc WebSocket behind nginx: wss://<api host>/api/ws?src=<stream>
// Stream names (cam<CameraID>) come from /api/cameras; Flask registers them
// in go2rtc and nginx allows only that pattern.
export function streamUrl(streamId) {
  const api = new URL(axios.defaults.baseURL, window.location.href);
  api.protocol = api.protocol === "https:" ? "wss:" : "ws:";
  return new URL("ws?src=" + encodeURIComponent(streamId), api).href;
}
