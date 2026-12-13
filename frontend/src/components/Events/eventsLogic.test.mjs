import { test } from "node:test";
import assert from "node:assert/strict";
import { describeEvent, shortTime, snapshotUrl, missingText, isoDay } from "./eventsLogic.mjs";

test("alarm names the zone and the sensor", () => {
  const e = describeEvent({ Type: "alarm", AreaName: "Garáž", SensorName: "Dveře" });
  assert.equal(e.title, "Poplach – Garáž");
  assert.equal(e.subtitle, "Dveře");
  assert.equal(e.color, "red");
  assert.equal(e.alarm, true);
});

test("old alarm rows without Type are alarms", () => {
  assert.equal(describeEvent({ AreaName: "Garáž", SensorName: "Dveře" }).alarm, true);
});

test("camera events", () => {
  assert.equal(describeEvent({ Type: "camera_offline", SensorName: "Garáž" }).title, "Kamera Garáž offline");
  assert.equal(describeEvent({ Type: "camera_online", SensorName: "Garáž" }).title, "Kamera Garáž zase online");
  const guard = describeEvent({ Type: "camera_guard", SensorName: "Garáž", Detail: "off", UserName: "jarda" });
  assert.equal(guard.title, "Kamera Garáž nehlídá");
  assert.equal(guard.subtitle, "jarda");
  assert.equal(describeEvent({ Type: "camera_guard", SensorName: "Garáž", Detail: "on" }).title, "Kamera Garáž hlídá");
});

test("arming names who did it", () => {
  const e = describeEvent({ Type: "armed", AreaName: "Celý dům", UserName: "jarda" });
  assert.equal(e.title, "Zastřeženo – Celý dům");
  assert.equal(e.subtitle, "jarda");
  assert.equal(describeEvent({ Type: "disarmed", AreaName: "Garáž", UserName: null }).subtitle, "");
});

test("arming failure shows the reason", () => {
  const e = describeEvent({ Type: "arm_failed", Detail: "Alarm kamery Garáž se nepodařilo zapnout: timeout." });
  assert.equal(e.title, "Zastřežení selhalo");
  assert.equal(e.subtitle, "Alarm kamery Garáž se nepodařilo zapnout: timeout.");
});

test("low disk says how many snapshots went", () => {
  const e = describeEvent({ Type: "disk_low", Detail: "12" });
  assert.equal(e.title, "Málo místa na disku");
  assert.equal(e.subtitle, "smazáno 12 nejstarších snímků");
});

test("unknown type is still shown", () => {
  const e = describeEvent({ Type: "gate_open", AreaName: null });
  assert.equal(e.title, "gate_open");
  assert.equal(e.alarm, false);
});

test("short time", () => {
  assert.equal(shortTime("2026-12-10 14:32:05"), "10. 12. 14:32:05");
  assert.equal(shortTime("2026-01-02T03:04:05"), "2. 1. 03:04:05");
  assert.equal(shortTime(null), "");
});

test("snapshot url next to the API", () => {
  assert.equal(snapshotUrl("ab-12", "https://www.lufihome.cz/api/"), "https://www.lufihome.cz/api/snapshots/ab-12");
  assert.equal(snapshotUrl("ab-12", "/api"), "/api/snapshots/ab-12");
});

test("missing snapshot names the camera", () => {
  assert.equal(missingText("Garáž"), "Snímek z kamery Garáž se nepodařilo pořídit");
});

test("day for the API in local time", () => {
  assert.equal(isoDay(new Date(2026, 0, 5, 23, 30)), "2026-01-05");
});
