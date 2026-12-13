<template>
  <!-- One camera of the carousel: streams only while active (visible slide, page shown) -->
  <div ref="frame" class="frame" :class="{ alarm: camera.alarm }">
    <video ref="video" class="video" autoplay muted playsinline @volumechange="muted = $refs.video.muted"></video>
    <div v-if="!camera.online" class="center hatched flex-column ga-2 text-body-2">
      <v-icon size="32" icon="mdi-lan-disconnect"></v-icon>
      <div>{{ offlineText }}</div>
      <v-btn size="small" variant="tonal" prepend-icon="mdi-refresh" @click="$emit('refresh')">Zkusit znovu</v-btn>
    </div>
    <div v-else-if="state === 'loading'" class="center">
      <v-progress-circular indeterminate color="grey-lighten-1"></v-progress-circular>
    </div>
    <div v-else-if="state === 'error'" class="center flex-column ga-2 text-body-2">
      <v-icon size="32" icon="mdi-video-off-outline"></v-icon>
      <div>Obraz se nepodařilo načíst</div>
      <v-btn size="small" variant="tonal" prepend-icon="mdi-refresh" @click="start">Zkusit znovu</v-btn>
    </div>
    <div class="overlay d-flex align-center">
      <span class="text-body-2 font-weight-bold">{{ camera.Name }}</span>
      <v-chip v-if="!camera.online" class="ml-2" size="x-small" color="red-lighten-1" variant="flat">offline</v-chip>
      <v-chip v-if="camera.alarm" class="ml-2 font-weight-bold" size="x-small" color="red" variant="flat" prepend-icon="mdi-alarm-light">POPLACH</v-chip>
      <v-spacer></v-spacer>
      <template v-if="camera.online">
        <v-btn size="small" variant="text" :icon="muted ? 'mdi-volume-off' : 'mdi-volume-high'" :aria-label="muted ? 'Zapnout zvuk' : 'Vypnout zvuk'" @click="toggleSound"></v-btn>
        <v-btn size="small" variant="text" icon="mdi-fullscreen" aria-label="Celá obrazovka" @click="fullscreen"></v-btn>
      </template>
    </div>
  </div>
</template>

<script>
import axios from "axios";
import { createStreamController } from "./streamController.mjs";
import { openMseStream } from "./msePlayer";
import { streamUrl } from "./cameras";

export default {
  props: {
    camera: { type: Object, required: true }, // {CameraID, Name, StreamID, online, alarm}
    active: { type: Boolean, default: false },
  },
  emits: ["refresh"],
  data() {
    return {
      state: "idle",
      muted: true, // browsers only autoplay muted video
    };
  },
  computed: {
    // stream only the visible slide of an online camera (saves mobile data)
    shouldPlay() {
      return this.active && this.camera.online;
    },
    offlineText() {
      const since = this.camera.offlineSince && new Date(this.camera.offlineSince);
      if (!since || isNaN(since)) return "Kamera offline";
      return "Kamera offline od " + since.toLocaleTimeString("cs-CZ", { hour: "2-digit", minute: "2-digit" });
    },
  },
  watch: {
    shouldPlay(play) {
      if (play) this.start();
      else this.controller.stop();
    },
    "camera.StreamID"() {
      if (this.shouldPlay) this.start();
    },
  },
  mounted() {
    this.controller = createStreamController({
      // checktoken via axios: an expired access token is refreshed first,
      // so nginx's auth_request on /api/ws lets the WebSocket through
      checkToken: () => axios.get("auth/checktoken"),
      openStream: (callbacks) => openMseStream(this.$refs.video, streamUrl(this.camera.StreamID), callbacks),
      onState: (state) => (this.state = state),
    });
    if (this.shouldPlay) this.start();
  },
  beforeUnmount() {
    // also runs on logout (App unmounts the dashboard) and camera deletion
    this.controller.stop();
  },
  methods: {
    start() {
      this.controller.start();
    },
    toggleSound() {
      const video = this.$refs.video;
      video.muted = !video.muted; // @volumechange updates this.muted
      if (!video.muted && video.paused) video.play().catch(() => {});
    },
    fullscreen() {
      const frame = this.$refs.frame;
      const video = this.$refs.video;
      if (document.fullscreenElement) document.exitFullscreen();
      else if (frame.requestFullscreen) frame.requestFullscreen().catch(() => {});
      else if (video.webkitEnterFullscreen) video.webkitEnterFullscreen(); // iPhone
    },
  },
};
</script>

<style scoped>
.frame {
  position: relative;
  aspect-ratio: 16 / 9;
  width: 100%;
  overflow: hidden;
  border-radius: 6px;
  background: #111;
  color: #fff;
}
.frame:fullscreen {
  border-radius: 0;
}
/* this camera's motion raised the alarm: blinking red frame until disarmed */
.frame.alarm::after {
  content: "";
  position: absolute;
  inset: 0;
  border: 4px solid #f44336;
  border-radius: inherit;
  pointer-events: none;
  animation: alarm-blink 0.8s steps(1, end) infinite;
}
@keyframes alarm-blink {
  50% {
    border-color: transparent;
  }
}
@media (prefers-reduced-motion: reduce) {
  .frame.alarm::after {
    animation: none;
  }
}
.video {
  width: 100%;
  height: 100%;
  object-fit: contain;
  display: block;
}
.center {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #bdbdbd;
}
.hatched {
  background: repeating-linear-gradient(45deg, #1b1b1b 0 10px, #262626 10px 20px);
}
.overlay {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  padding: 0 4px 0 8px;
  background: linear-gradient(transparent, rgba(0, 0, 0, 0.7));
}
</style>
