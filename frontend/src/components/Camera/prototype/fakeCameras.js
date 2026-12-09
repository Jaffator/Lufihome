// PROTOTYPE — throwaway (Wayfinder #9). Fake cameras shared by all variants; state in memory only.
import { reactive } from "vue";

const all = [
  { id: 1, name: "Garáž", zone: "Garáž", zoneArmed: true, online: true, manual: null, lastMotion: "13:58", hue: 30 },
  { id: 2, name: "Vchod", zone: "Dům", zoneArmed: false, online: true, manual: null, lastMotion: "12:41", hue: 200 },
  { id: 3, name: "Zahrada", zone: "Zahrada", zoneArmed: false, online: false, offlineSince: "13:52", manual: null, lastMotion: "11:07", hue: 110 },
];

export const cams = reactive(all.map((c) => ({ ...c })));

// Is the camera's own detection + siren on? Manual switch wins until the next arm/disarm (#8).
export function guarding(cam) {
  return cam.manual === null ? cam.zoneArmed : cam.manual;
}

export function toggleGuard(cam) {
  cam.manual = !guarding(cam);
}

export function visibleCams(count, alarm) {
  return cams.slice(0, count).map((c) => Object.assign(c, { alarm: alarm && c.id === 1 }));
}
