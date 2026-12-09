// Run: npm test (node --test, no extra dependencies)
import { test } from "node:test";
import assert from "node:assert/strict";
import { keepSelection } from "./carousel.mjs";

const cams = (...ids) => ids.map((id) => ({ CameraID: id }));

test("stays on the same camera when the list is reloaded", () => {
  assert.equal(keepSelection(cams(1, 2, 3), cams(1, 2, 3), 1), 1);
});

test("follows the camera when another one is added before it", () => {
  assert.equal(keepSelection(cams(2, 3), cams(1, 2, 3), 1), 2);
});

test("selected camera deleted: stays at the same place, clamped to the end", () => {
  assert.equal(keepSelection(cams(1, 2, 3), cams(1, 2), 2), 1);
  assert.equal(keepSelection(cams(1, 2, 3), cams(1, 3), 1), 1);
});

test("empty list gives 0", () => {
  assert.equal(keepSelection(cams(1), [], 0), 0);
  assert.equal(keepSelection([], cams(1, 2), 0), 0);
});
