// Minimal go2rtc MSE client: H.264 + audio as fragmented MP4 over WebSocket.
// Protocol (go2rtc /api/ws): send {type:"mse", value:"<supported codecs>"},
// receive {type:"mse", value:"<mime type>"} and then binary MP4 segments.
// iPhone (iOS 17.1+) has ManagedMediaSource instead of MediaSource.

const CODECS = ["avc1.640029", "avc1.64002A", "avc1.640033", "hvc1.1.6.L153.B0", "mp4a.40.2", "mp4a.40.5", "flac", "opus"];
const STALL_TIMEOUT_MS = 15000; // no data for this long = stream failed
const KEEP_BUFFER_S = 10; // older video is removed from the buffer
const MAX_LAG_S = 3; // jump to the live edge when playback falls further behind

export function openMseStream(video, url, { onPlaying, onError }) {
  const MS = window.ManagedMediaSource || window.MediaSource;
  let closed = false;
  let ws = null;
  let sb = null;
  let pending = [];
  let watchdog = null;
  let objectUrl = null;

  function fail() {
    if (closed) return;
    close();
    onError();
  }

  function kick() {
    clearTimeout(watchdog);
    watchdog = setTimeout(fail, STALL_TIMEOUT_MS);
  }

  function handlePlaying() {
    if (!closed) onPlaying();
  }

  function pump() {
    if (closed || !sb || sb.updating) return;
    try {
      if (pending.length) {
        const size = pending.reduce((n, b) => n + b.byteLength, 0);
        const data = new Uint8Array(size);
        let offset = 0;
        for (const b of pending) {
          data.set(new Uint8Array(b), offset);
          offset += b.byteLength;
        }
        pending = [];
        sb.appendBuffer(data);
        return;
      }
      if (!sb.buffered.length) return;
      const start = sb.buffered.start(0);
      const end = sb.buffered.end(sb.buffered.length - 1);
      if (end - start > KEEP_BUFFER_S) {
        sb.remove(start, end - KEEP_BUFFER_S / 2);
        return;
      }
      if (video.currentTime < end - MAX_LAG_S) video.currentTime = end - 0.5;
      if (video.paused) video.play().catch(() => {});
    } catch (e) {
      fail();
    }
  }

  function onSourceOpen() {
    if (closed) return;
    ws = new WebSocket(url);
    ws.binaryType = "arraybuffer";
    ws.onopen = () => {
      const codecs = CODECS.filter((c) => MS.isTypeSupported(`video/mp4; codecs="${c}"`));
      ws.send(JSON.stringify({ type: "mse", value: codecs.join() }));
    };
    ws.onmessage = (ev) => {
      kick();
      if (typeof ev.data === "string") {
        const msg = JSON.parse(ev.data);
        if (msg.type === "mse" && !sb) {
          try {
            sb = ms.addSourceBuffer(msg.value);
            sb.mode = "segments";
            sb.addEventListener("updateend", pump);
          } catch (e) {
            fail();
          }
        } else if (msg.type === "error") {
          fail();
        }
        return;
      }
      if (!sb) return;
      pending.push(ev.data);
      pump();
    };
    ws.onerror = fail;
    ws.onclose = fail;
  }

  function close() {
    if (closed) return;
    closed = true;
    clearTimeout(watchdog);
    video.removeEventListener("playing", handlePlaying);
    if (ws) {
      ws.onopen = ws.onmessage = ws.onerror = ws.onclose = null;
      ws.close();
    }
    if (ms && ms.readyState === "open") {
      try {
        ms.endOfStream();
      } catch (e) {
        // already ended
      }
    }
    video.pause();
    video.removeAttribute("src");
    video.srcObject = null;
    video.load();
    if (objectUrl) URL.revokeObjectURL(objectUrl);
  }

  if (!MS) {
    setTimeout(onError);
    return { close() {} };
  }

  const ms = new MS();
  ms.addEventListener("sourceopen", onSourceOpen, { once: true });
  video.addEventListener("playing", handlePlaying);
  kick();
  if (window.ManagedMediaSource && ms instanceof window.ManagedMediaSource) {
    video.disableRemotePlayback = true; // required for ManagedMediaSource on iPhone
    video.srcObject = ms;
  } else {
    objectUrl = URL.createObjectURL(ms);
    video.src = objectUrl;
  }

  return { close };
}
