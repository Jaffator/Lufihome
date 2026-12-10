// How the one event log (issue #19) shows a row: AlarmEventLog with Type,
// AreaName, SensorName (a camera's name for camera events), UserName, Detail.

const KINDS = {
  alarm: (e) => ({ icon: "mdi-alarm-light", color: "red", title: `Poplach – ${e.AreaName}`, subtitle: e.SensorName }),
  camera_offline: (e) => ({ icon: "mdi-lan-disconnect", color: "orange", title: `Kamera ${e.SensorName} offline` }),
  camera_online: (e) => ({ icon: "mdi-lan-connect", color: "green", title: `Kamera ${e.SensorName} zase online` }),
  arm_failed: (e) => ({ icon: "mdi-alert-outline", color: "orange", title: "Zastřežení selhalo", subtitle: e.Detail }),
  camera_guard: (e) => ({
    icon: "mdi-cctv",
    color: "grey-lighten-1",
    title: `Kamera ${e.SensorName} ${e.Detail === "on" ? "hlídá" : "nehlídá"}`,
    subtitle: e.UserName,
  }),
  armed: (e) => ({ icon: "mdi-lock", color: "grey-lighten-1", title: `Zastřeženo – ${e.AreaName}`, subtitle: e.UserName }),
  disk_low: (e) => ({ icon: "mdi-harddisk", color: "orange", title: "Málo místa na disku", subtitle: `smazáno ${e.Detail} nejstarších snímků` }),
  disarmed: (e) => ({ icon: "mdi-lock-open-variant", color: "grey-lighten-1", title: `Odstřeženo – ${e.AreaName}`, subtitle: e.UserName }),
};

export function describeEvent(event) {
  const type = event.Type || "alarm"; // rows from before #19 are alarms
  const kind = KINDS[type];
  const shown = kind ? kind(event) : { icon: "mdi-information-outline", color: "grey", title: type };
  return { ...shown, subtitle: shown.subtitle || "", alarm: type === "alarm" };
}

// "2026-12-10 14:32:05" (the server's local time) -> "10. 12. 14:32:05"
export function shortTime(stamp) {
  const m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}:\d{2}:\d{2})/.exec(stamp || "");
  return m ? `${Number(m[3])}. ${Number(m[2])}. ${m[4]}` : "";
}

export function snapshotUrl(id, apiBase) {
  return `${apiBase.replace(/\/+$/, "")}/snapshots/${encodeURIComponent(id)}`;
}

export function missingText(cameraName) {
  return `Snímek z kamery ${cameraName} se nepodařilo pořídit`;
}

// Date -> "YYYY-MM-DD" of its local day (the API filters whole days)
export function isoDay(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}
