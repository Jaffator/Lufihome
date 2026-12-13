// "poslední pohyb" under the camera picture (#9, #17).
// iso: the server's local time without a zone (Cameras.LastMotion), or null.

const pad = (n) => String(n).padStart(2, "0");
const time = (d) => `${d.getHours()}:${pad(d.getMinutes())}`;
const day = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();

export function lastMotionText(iso, now = new Date()) {
  const when = iso ? new Date(iso) : null;
  if (!when || Number.isNaN(when.getTime())) return "zatím žádný pohyb";
  const days = Math.round((day(now) - day(when)) / 86400000);
  if (days === 0) return `poslední pohyb dnes ${time(when)}`;
  if (days === 1) return `poslední pohyb včera ${time(when)}`;
  const year = when.getFullYear() === now.getFullYear() ? "" : ` ${when.getFullYear()}`;
  return `poslední pohyb ${when.getDate()}. ${when.getMonth() + 1}.${year} ${time(when)}`;
}
