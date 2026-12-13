// Web Push on this device (issue #18): allow notifications, keep the server's
// copy of this device's subscription current. The service worker that shows
// them is src/service-worker.js (production build only).
import axios from "axios";
import { deviceName, pushSupport, urlBase64ToUint8Array } from "./webPushLogic.mjs";

export function support() {
  return pushSupport({
    serviceWorker: "serviceWorker" in navigator,
    pushManager: "PushManager" in window,
    notification: "Notification" in window,
    standalone: window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true,
    userAgent: navigator.userAgent,
  });
}

export function permission() {
  return "Notification" in window ? Notification.permission : "default";
}

function thisDeviceName() {
  return deviceName(navigator.userAgent, navigator.maxTouchPoints || 0);
}

// registerServiceWorker.js registers it in the production build only;
// without it serviceWorker.ready would never resolve.
async function registration() {
  const reg = await navigator.serviceWorker.getRegistration();
  if (!reg) throw new Error("Notifikace fungují jen v nainstalované (produkční) verzi LufiHome.");
  return navigator.serviceWorker.ready;
}

async function send(subscription) {
  await axios.post("/push/subscribe", { subscription: subscription.toJSON(), deviceName: thisDeviceName() });
}

// "Povolit notifikace na tomto zařízení". Must run straight from the click:
// iOS asks for the permission only from a user gesture.
export async function enable() {
  const keyRequest = axios.get("/push/key");
  const granted = await Notification.requestPermission();
  if (granted !== "granted") {
    throw new Error("Notifikace nejsou povolené. Povolte je v nastavení prohlížeče / telefonu.");
  }
  const { publicKey } = (await keyRequest).data;
  const reg = await registration();
  let subscription = await reg.pushManager.getSubscription();
  if (!subscription) {
    subscription = await reg.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: urlBase64ToUint8Array(publicKey),
    });
  }
  await send(subscription);
  return subscription.endpoint;
}

// Endpoint of this device's subscription, or null.
export async function currentEndpoint() {
  if (!support().ok) return null;
  const reg = await navigator.serviceWorker.getRegistration();
  if (!reg) return null;
  const subscription = await reg.pushManager.getSubscription();
  return subscription ? subscription.endpoint : null;
}

// "Odebrat" of this very device: also stop the browser's subscription, or
// the next resync would add it again.
export async function disableThisDevice() {
  const reg = await registration();
  const subscription = await reg.pushManager.getSubscription();
  if (subscription) await subscription.unsubscribe();
}

// After login / app start: the browser may have renewed the subscription;
// send it again (the server updates it in place). Never throws.
export async function resync() {
  try {
    if (permission() !== "granted" || !support().ok) return;
    const reg = await registration();
    const subscription = await reg.pushManager.getSubscription();
    if (subscription) await send(subscription);
  } catch (err) {
    console.log("Web Push resync failed", err);
  }
}
