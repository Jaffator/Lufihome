// Run: npm test (node --test, no extra dependencies)
import { test } from "node:test";
import assert from "node:assert/strict";
import { deviceName, pushSupport, notificationFromPush, urlBase64ToUint8Array } from "./webPushLogic.mjs";

const UA = {
  iphone: "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1",
  android: "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36",
  androidFirefox: "Mozilla/5.0 (Android 14; Mobile; rv:133.0) Gecko/133.0 Firefox/133.0",
  windowsEdge: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0",
  mac: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
  ipadDesktop: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
};

// ---------------- device name ----------------
test("device name from the browser", () => {
  assert.equal(deviceName(UA.iphone), "iPhone · Safari");
  assert.equal(deviceName(UA.android), "Android · Chrome");
  assert.equal(deviceName(UA.androidFirefox), "Android · Firefox");
  assert.equal(deviceName(UA.windowsEdge), "Windows · Edge");
  assert.equal(deviceName(UA.mac), "Mac · Safari");
  assert.equal(deviceName("something else"), "Zařízení");
});

test("iPad that says it is a Mac is an iPad", () => {
  assert.equal(deviceName(UA.ipadDesktop, 5), "iPad · Safari");
});

// ---------------- can this device get notifications? ----------------
const full = { serviceWorker: true, pushManager: true, notification: true, standalone: false };

test("Android browser can subscribe", () => {
  assert.deepEqual(pushSupport({ ...full, userAgent: UA.android }), { ok: true });
});

test("iPhone in Safari must be added to the home screen first", () => {
  const r = pushSupport({ ...full, pushManager: false, notification: false, userAgent: UA.iphone });
  assert.equal(r.ok, false);
  assert.equal(r.reason, "ios-home-screen");
});

test("iPhone app on the home screen can subscribe", () => {
  assert.deepEqual(pushSupport({ ...full, standalone: true, userAgent: UA.iphone }), { ok: true });
});

test("old iPhone without Web Push in the home screen app", () => {
  const r = pushSupport({ ...full, standalone: true, pushManager: false, userAgent: UA.iphone });
  assert.equal(r.reason, "ios-too-old");
});

test("browser without Web Push", () => {
  const r = pushSupport({ ...full, pushManager: false, userAgent: UA.windowsEdge });
  assert.equal(r.reason, "unsupported");
});

// ---------------- what the service worker shows ----------------
test("alarm notification opens its detail", () => {
  const n = notificationFromPush({ title: "🚨 Poplach – Garáž", body: "Dveře · 14:32", url: "/events?alarm=42", tag: "alarm-Garáž" });
  assert.equal(n.title, "🚨 Poplach – Garáž");
  assert.equal(n.options.body, "Dveře · 14:32");
  assert.equal(n.options.tag, "alarm-Garáž");
  assert.equal(n.options.renotify, true); // a repeated alarm rings again, replacing the old one
  assert.deepEqual(n.options.data, { url: "/events?alarm=42" });
  assert.equal(n.options.icon, undefined); // no big logo on the right: the app icon on the left is enough
  assert.equal(n.options.badge, "/img/icons/badge-96x96.png"); // white shield in the status bar
  assert.equal(n.options.image, undefined);
});

test("snapshot is passed on as the image (Android shows it)", () => {
  const n = notificationFromPush({ title: "t", body: "b", url: "/", image: "https://www.lufihome.cz/api/snapshots/x?sig=1" });
  assert.equal(n.options.image, "https://www.lufihome.cz/api/snapshots/x?sig=1");
});

test("snapshot link of this site (a path) is passed on too", () => {
  const link = "/api/snapshots/0b6c?exp=1&sig=abc";
  assert.equal(notificationFromPush({ title: "t", image: link }).options.image, link);
  for (const bad of ["//evil.example/x.jpg", "javascript:alert(1)", "/elsewhere/x.jpg", 42]) {
    assert.equal(notificationFromPush({ title: "t", image: bad }).options.image, undefined);
  }
});

test("broken payload still shows a notification (iOS revokes silent pushes)", () => {
  for (const payload of [null, undefined, "not json", {}]) {
    const n = notificationFromPush(payload);
    assert.equal(n.title, "LufiHome");
    assert.equal(n.options.data.url, "/");
  }
});

test("foreign url is not opened", () => {
  const n = notificationFromPush({ title: "t", body: "b", url: "https://evil.example/" });
  assert.equal(n.options.data.url, "/");
});

// ---------------- VAPID key for pushManager.subscribe ----------------
test("VAPID public key to bytes", () => {
  const bytes = urlBase64ToUint8Array("BAEC_-8");
  assert.deepEqual([...bytes], [4, 1, 2, 255, 239]);
});
