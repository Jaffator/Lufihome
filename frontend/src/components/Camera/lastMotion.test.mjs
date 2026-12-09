// Run: npm test (node --test, no extra dependencies)
import { test } from "node:test";
import assert from "node:assert/strict";
import { lastMotionText } from "./lastMotion.mjs";

const now = new Date(2026, 11, 9, 22, 30, 0); // 9. 12. 2026 22:30 local time

test("no motion yet", () => {
  assert.equal(lastMotionText(null, now), "zatím žádný pohyb");
});

test("today shows only the time", () => {
  assert.equal(lastMotionText("2026-12-09T08:05:00", now), "poslední pohyb dnes 8:05");
});

test("yesterday", () => {
  assert.equal(lastMotionText("2026-12-08T23:59:10", now), "poslední pohyb včera 23:59");
});

test("older shows the date", () => {
  assert.equal(lastMotionText("2026-12-01T14:00:00", now), "poslední pohyb 1. 12. 14:00");
});

test("another year shows the year", () => {
  assert.equal(lastMotionText("2025-12-31T09:15:00", now), "poslední pohyb 31. 12. 2025 9:15");
});

test("unreadable time is treated as none", () => {
  assert.equal(lastMotionText("garbage", now), "zatím žádný pohyb");
});
