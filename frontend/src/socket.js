import { reactive } from "vue";

export const state = reactive({
  connected: false,
});

// // "undefined" means the URL will be computed from the `window.location` object
// const URL = config_baseurl.baseURL;
// const URL = process.env.NODE_ENV === "http://192.168.0.107:5000";
const URL = process.env.NODE_ENV === "production" ? "https://www.lufihome.cz" : "http://192.168.0.107:5000";
// const URL = process.env.NODE_ENV === "production" ? undefined : "http://95.85.210.12";
// const URL = process.env.NODE_ENV === "https://192.168.0.107:5000";

// withCredentials: the server lets in only logged-in users (access cookie)
export const socket = io(URL, { withCredentials: true });

// The server refuses a connection without a valid login (logged out, or the
// access token expired and was not renewed yet). socket.io does not retry a
// refused connection by itself, so try again later: any API call renews the
// token meanwhile, and logging in reloads the page.
const RETRY_MIN_MS = 5000;
const RETRY_MAX_MS = 60000;
let retryDelay = RETRY_MIN_MS;
let retryTimer = null;

socket.on("connect_error", () => {
  if (socket.active || retryTimer) return; // a network error: socket.io retries itself
  retryTimer = setTimeout(() => {
    retryTimer = null;
    socket.connect();
  }, retryDelay);
  retryDelay = Math.min(retryDelay * 2, RETRY_MAX_MS);
});

socket.on("connect", () => {
  state.connected = socket.connected;
  retryDelay = RETRY_MIN_MS;
});

socket.on("disconnect", () => {
  state.connected = false;
});
