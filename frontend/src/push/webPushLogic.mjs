// Web Push without the browser APIs (issue #18), so node --test can check it.
// Used by webPush.js (the page) and service-worker.js.

// White shield on transparent: Android shows it in the status bar. No `icon`:
// Android would show it as a big picture on the right, next to the app icon.
const BADGE = "/img/icons/badge-96x96.png";

// "iPhone · Safari": how a device is listed under Edit account.
// maxTouchPoints tells an iPad that asks for the desktop site from a Mac.
export function deviceName(userAgent = "", maxTouchPoints = 0) {
  const ua = userAgent || "";
  let os = null;
  if (/iPhone/.test(ua)) os = "iPhone";
  else if (/iPad/.test(ua) || (/Macintosh/.test(ua) && maxTouchPoints > 1)) os = "iPad";
  else if (/Android/.test(ua)) os = "Android";
  else if (/Windows/.test(ua)) os = "Windows";
  else if (/Macintosh/.test(ua)) os = "Mac";
  else if (/Linux/.test(ua)) os = "Linux";

  let browser = null;
  if (/Edg\//.test(ua)) browser = "Edge";
  else if (/Firefox\/|FxiOS/.test(ua)) browser = "Firefox";
  else if (/Chrome\/|CriOS/.test(ua)) browser = "Chrome";
  else if (/Safari\//.test(ua)) browser = "Safari";

  if (!os && !browser) return "Zařízení";
  return [os, browser].filter(Boolean).join(" · ");
}

function isIos(userAgent) {
  return /iPhone|iPad|iPod/.test(userAgent || "");
}

// Can this device get notifications now? {ok} or {ok: false, reason}:
// ios-home-screen: iPhone (iOS 16.4+) only as the app added to the home screen;
// ios-too-old: added, but iOS older than 16.4; unsupported: browser without Web Push.
export function pushSupport({ serviceWorker, pushManager, notification, standalone, userAgent }) {
  if (serviceWorker && pushManager && notification) return { ok: true };
  if (isIos(userAgent)) return { ok: false, reason: standalone ? "ios-too-old" : "ios-home-screen" };
  return { ok: false, reason: "unsupported" };
}

// Only paths of this app are opened on tap.
function safeUrl(url) {
  return typeof url === "string" && url.startsWith("/") && !url.startsWith("//") ? url : "/";
}

// The push payload ({title, body, url, tag, image}) -> showNotification(title, options).
// Always something to show: iOS takes the permission away after a silent push.
export function notificationFromPush(payload) {
  const p = payload && typeof payload === "object" ? payload : {};
  const options = {
    body: typeof p.body === "string" ? p.body : "",
    badge: BADGE,
    data: { url: safeUrl(p.url) },
  };
  if (typeof p.tag === "string" && p.tag) {
    options.tag = p.tag;
    options.renotify = true;
  }
  // a signed snapshot link of this site (#19): resolved against the service worker's origin
  if (typeof p.image === "string" && (p.image.startsWith("https://") || p.image.startsWith("/api/snapshots/"))) {
    options.image = p.image;
  }
  return { title: typeof p.title === "string" && p.title ? p.title : "LufiHome", options };
}

// VAPID public key (base64url) -> applicationServerKey
export function urlBase64ToUint8Array(base64String) {
  const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(base64);
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}
