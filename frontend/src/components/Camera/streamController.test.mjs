// Run: npm test (node --test, no extra dependencies)
import { test } from "node:test";
import assert from "node:assert/strict";
import { createStreamController, RETRY_DELAY_MS } from "./streamController.mjs";

const tick = () => new Promise((r) => setImmediate(r));

function setup({ tokenOk = true } = {}) {
  const states = [];
  const streams = [];
  const timers = [];
  const ctl = createStreamController({
    checkToken: () => (tokenOk ? Promise.resolve() : Promise.reject(new Error("401"))),
    openStream: (cb) => {
      const s = { ...cb, closed: false, close() { s.closed = true; } };
      streams.push(s);
      return s;
    },
    onState: (s) => states.push(s),
    setTimer: (fn, ms) => {
      const t = { fn, ms, cleared: false };
      timers.push(t);
      return t;
    },
    clearTimer: (t) => t && (t.cleared = true),
  });
  const fire = () => {
    const t = timers.filter((x) => !x.cleared).pop();
    t.cleared = true;
    t.fn();
  };
  return { ctl, states, streams, timers, fire, last: () => states[states.length - 1] };
}

test("checks the token before opening the stream, then plays", async () => {
  const { ctl, streams, last } = setup();
  ctl.start();
  assert.equal(last(), "loading");
  assert.equal(streams.length, 0); // not before checktoken resolved
  await tick();
  assert.equal(streams.length, 1);
  streams[0].onPlaying();
  assert.equal(last(), "playing");
});

test("a failed stream is retried once automatically after 5 s", async () => {
  const { ctl, streams, timers, fire, last } = setup();
  ctl.start();
  await tick();
  streams[0].onError();
  assert.ok(streams[0].closed);
  assert.equal(timers.at(-1).ms, RETRY_DELAY_MS);
  assert.equal(RETRY_DELAY_MS, 5000);
  assert.equal(last(), "loading");
  fire();
  await tick();
  assert.equal(streams.length, 2);
  streams[1].onError();
  assert.equal(last(), "error"); // no second automatic attempt
  assert.equal(timers.filter((t) => !t.cleared).length, 0);
});

test("manual retry after an error opens the stream again with a fresh automatic attempt", async () => {
  const { ctl, streams, fire, last } = setup();
  ctl.start();
  await tick();
  streams[0].onError();
  fire();
  await tick();
  streams[1].onError();
  assert.equal(last(), "error");
  ctl.start(); // "Zkusit znovu"
  await tick();
  streams[2].onError();
  assert.equal(last(), "loading"); // automatic retry available again
});

test("successful playback re-arms the automatic retry", async () => {
  const { ctl, streams, fire, last } = setup();
  ctl.start();
  await tick();
  streams[0].onError();
  fire();
  await tick();
  streams[1].onPlaying();
  streams[1].onError(); // e.g. Wi-Fi drop later on
  assert.equal(last(), "loading");
});

test("token check failure ends in an error after the automatic attempt", async () => {
  const { ctl, streams, fire, last } = setup({ tokenOk: false });
  ctl.start();
  await tick();
  assert.equal(streams.length, 0);
  fire();
  await tick();
  assert.equal(last(), "error");
  assert.equal(streams.length, 0);
});

test("stop closes the stream and cancels a pending retry", async () => {
  const { ctl, streams, timers, last } = setup();
  ctl.start();
  await tick();
  streams[0].onError();
  ctl.stop();
  assert.equal(last(), "idle");
  assert.ok(timers.every((t) => t.cleared));
  ctl.start();
  await tick();
  ctl.stop();
  assert.ok(streams[1].closed);
});

test("stop during the token check never opens the stream", async () => {
  const { ctl, streams, last } = setup();
  ctl.start();
  ctl.stop();
  await tick();
  assert.equal(streams.length, 0);
  assert.equal(last(), "idle");
});

test("events from a closed stream are ignored", async () => {
  const { ctl, streams, timers, last } = setup();
  ctl.start();
  await tick();
  ctl.stop();
  streams[0].onError();
  streams[0].onPlaying();
  assert.equal(last(), "idle");
  assert.equal(timers.length, 0);
});
