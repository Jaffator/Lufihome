// Lifecycle of one camera stream, independent of Vue and the player.
// start(): check the token (axios refreshes it if needed), then open the
// stream. A failure is retried once automatically after RETRY_DELAY_MS; a
// second failure ends in "error" until start() is called again ("Zkusit znovu").
// stop(): close the stream and cancel a pending retry (logout, hidden page).
// States: "idle" | "loading" | "playing" | "error".

export const RETRY_DELAY_MS = 5000;

export function createStreamController({ checkToken, openStream, onState, setTimer = setTimeout, clearTimer = clearTimeout }) {
  let generation = 0; // bumped on every open/stop; stale callbacks compare against it
  let stream = null;
  let timer = null;
  let autoRetried = false;

  function closeStream() {
    if (stream) {
      stream.close();
      stream = null;
    }
  }

  function teardown() {
    generation++;
    clearTimer(timer);
    timer = null;
    closeStream();
  }

  function fail(gen) {
    if (gen !== generation) return;
    closeStream();
    if (autoRetried) {
      onState("error");
      return;
    }
    autoRetried = true;
    onState("loading");
    timer = setTimer(() => {
      timer = null;
      if (gen === generation) open();
    }, RETRY_DELAY_MS);
  }

  async function open() {
    teardown();
    const gen = generation;
    onState("loading");
    try {
      await checkToken();
    } catch (e) {
      fail(gen);
      return;
    }
    if (gen !== generation) return;
    stream = openStream({
      onPlaying: () => {
        if (gen !== generation) return;
        autoRetried = false;
        onState("playing");
      },
      onError: () => fail(gen),
    });
  }

  return {
    start() {
      autoRetried = false;
      open();
    },
    stop() {
      teardown();
      onState("idle");
    },
  };
}
