import axios from "axios";
import store from "./store";

function getCookie(name = "csrf_access_token") {
  const value = `; ${document.cookie}`;
  const parts = value.split(`; ${name}=`);
  if (parts.length === 2) return parts.pop().split(";").shift();
}

// Persistent login: on 401 renew the access token with the refresh cookie
// once and repeat the request. Parallel 401s share one refresh call.
let refreshing = null;
function refreshAccessToken() {
  if (!refreshing) {
    refreshing = axios
      .post("auth/refresh", {}, { headers: { "X-CSRF-TOKEN": getCookie("csrf_refresh_token") || "" }, _isRefresh: true })
      .then((response) => {
        store.commit("auth/setUser", response.data); // {username, role}, as after login
        return response;
      })
      .finally(() => {
        refreshing = null;
      });
  }
  return refreshing;
}

// axios.defaults.baseURL = "http://www.lufihome.cz/api/";
// axios.defaults.baseURL = "http://192.168.0.103:5000/api/";
axios.defaults.baseURL = "https://www.lufihome.cz/api/";
axios.defaults.withCredentials = true;

// must use interceptors if function getCookie() works for very request! -> this interceptor send x-csrf-token to every request header
axios.interceptors.request.use(
  (config) => {
    const token = getCookie();
    if (token && !config._isRefresh) {
      config.headers["X-CSRF-TOKEN"] = token;
    }
    return config;
  },
  (error) => {
    return Promise.reject(error);
  }
);

// this interceptor check every response if it autorized response or not
axios.interceptors.response.use(
  (response) => {
    return response;
  },
  (error) => {
    const config = error.config || {};
    if (!error.response || error.response.status !== 401) {
      return Promise.reject(error);
    }
    // refresh itself failed (expired / revoked) or already retried: log out
    if (config._isRefresh || config._retried) {
      store.dispatch("auth/logout");
      return Promise.reject(error);
    }
    return refreshAccessToken().then(
      () => axios({ ...config, _retried: true }),
      () => Promise.reject(error) // logout already dispatched for the refresh call
    );
  }
);
