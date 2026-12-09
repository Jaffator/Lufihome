<template>
  <!------------ Cameras card (variant A from #9) ----------->
  <v-container class="pa-1 mt-0 mb-1" fluid style="width: 100%">
    <v-card color="grey-darken-3" elevation="1" max-width="500" class="pa-0">
      <template v-slot:title>
        <v-icon class="ml-n1 mt-n2" icon="mdi-cctv" size="28"></v-icon>
        <span class="text-subtitle-1 ml-2">Kamery</span>
      </template>
      <div class="px-3 pb-3">
        <div ref="frame" class="frame">
          <video ref="video" class="video" autoplay muted playsinline @volumechange="muted = $refs.video.muted"></video>
          <div v-if="state === 'loading'" class="center">
            <v-progress-circular indeterminate color="grey-lighten-1"></v-progress-circular>
          </div>
          <div v-else-if="state === 'error'" class="center flex-column ga-2 text-body-2">
            <v-icon size="32" icon="mdi-video-off-outline"></v-icon>
            <div>Obraz se nepodařilo načíst</div>
            <v-btn size="small" variant="tonal" prepend-icon="mdi-refresh" @click="retry">Zkusit znovu</v-btn>
          </div>
          <div class="overlay d-flex align-center">
            <span class="text-body-2 font-weight-bold">{{ camera.name }}</span>
            <v-spacer></v-spacer>
            <v-btn size="small" variant="text" :icon="muted ? 'mdi-volume-off' : 'mdi-volume-high'" :aria-label="muted ? 'Zapnout zvuk' : 'Vypnout zvuk'" @click="toggleSound"></v-btn>
            <v-btn size="small" variant="text" icon="mdi-fullscreen" aria-label="Celá obrazovka" @click="fullscreen"></v-btn>
          </div>
        </div>
      </div>
    </v-card>
  </v-container>
</template>

<script>
import axios from "axios";
import { createStreamController } from "./streamController.mjs";
import { openMseStream } from "./msePlayer";
import { cameras, streamUrl } from "./cameras";

export default {
  data() {
    return {
      camera: cameras[0],
      state: "idle",
      muted: true, // browsers only autoplay muted video
    };
  },
  mounted() {
    this.controller = createStreamController({
      // checktoken via axios: an expired access token is refreshed first,
      // so nginx's auth_request on /api/ws lets the WebSocket through
      checkToken: () => axios.get("auth/checktoken"),
      openStream: (callbacks) => openMseStream(this.$refs.video, streamUrl(this.camera), callbacks),
      onState: (state) => (this.state = state),
    });
    document.addEventListener("visibilitychange", this.onVisibility);
    this.onVisibility();
  },
  beforeUnmount() {
    // also runs on logout: App unmounts the whole dashboard
    document.removeEventListener("visibilitychange", this.onVisibility);
    this.controller.stop();
  },
  methods: {
    onVisibility() {
      if (document.visibilityState === "hidden") this.controller.stop();
      else if (this.state === "idle") this.controller.start();
    },
    retry() {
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
.overlay {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  padding: 0 4px 0 8px;
  background: linear-gradient(transparent, rgba(0, 0, 0, 0.7));
}
</style>
