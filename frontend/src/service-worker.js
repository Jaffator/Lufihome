/* eslint-disable no-restricted-globals */
// Own service worker (issue #18): the PWA precache as before, plus Web Push.
// @vue/cli-plugin-pwa builds it with InjectManifest (vue.config.js); it runs
// only in the production build.
import { precacheAndRoute } from "workbox-precaching";
import { notificationFromPush } from "./push/webPushLogic.mjs";

precacheAndRoute(self.__WB_MANIFEST);

// as GenerateSW's skipWaiting did: a new version takes over at once
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let payload = null;
  try {
    payload = event.data ? event.data.json() : null;
  } catch (err) {
    payload = null;
  }
  // always show something: iOS revokes the permission after a silent push
  const { title, options } = notificationFromPush(payload);
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = new URL((event.notification.data && event.notification.data.url) || "/", self.location.origin).href;
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
      const open = windows.find((w) => w.url.startsWith(self.location.origin));
      if (open) {
        return open.focus().then((w) => (w || open).navigate(url));
      }
      return self.clients.openWindow(url);
    })
  );
});
