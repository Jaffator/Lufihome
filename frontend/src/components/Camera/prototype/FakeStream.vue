<template>
  <!-- PROTOTYPE — throwaway (Wayfinder #9). Stand-in for the go2rtc MSE player. -->
  <div class="fs" :style="{ '--hue': cam.hue }" :class="{ live: live && cam.online, alarm: cam.alarm }">
    <template v-if="cam.online">
      <div class="scene"></div>
      <div class="noise" v-if="live"></div>
      <div class="osd">{{ clock }}</div>
      <div class="badge" v-if="live"><span class="dot"></span>ŽIVĚ</div>
      <div class="badge snap" v-else>snímek · před {{ age }} s</div>
      <div class="alarmbadge" v-if="cam.alarm"><v-icon size="16" icon="mdi-alarm-light"></v-icon> POPLACH · pohyb</div>
      <slot></slot>
    </template>
    <div v-else class="offline">
      <v-icon size="36" icon="mdi-video-off-outline"></v-icon>
      <div>Kamera offline od {{ cam.offlineSince }}</div>
    </div>
  </div>
</template>

<script>
export default {
  props: { cam: Object, live: Boolean },
  data() {
    return { now: new Date(), age: 12 };
  },
  mounted() {
    this.t = setInterval(() => {
      this.now = new Date();
      this.age = (this.age + 1) % 60;
    }, 1000);
  },
  unmounted() {
    clearInterval(this.t);
  },
  computed: {
    clock() {
      return this.now.toLocaleString("cs-CZ");
    },
  },
};
</script>

<style scoped>
.fs {
  position: relative;
  aspect-ratio: 16 / 9;
  width: 100%;
  overflow: hidden;
  border-radius: 6px;
  background: #111;
  color: #fff;
}
.fs.alarm {
  outline: 3px solid #ef5350;
}
.scene {
  position: absolute;
  inset: 0;
  background: linear-gradient(180deg, hsl(var(--hue) 15% 22%) 0 55%, hsl(var(--hue) 10% 14%) 55% 100%),
    radial-gradient(ellipse at 30% 40%, hsl(var(--hue) 30% 40% / 0.6), transparent 60%);
  background-blend-mode: screen;
  filter: saturate(0.6);
}
.scene::after {
  content: "";
  position: absolute;
  left: 18%;
  top: 22%;
  width: 26%;
  height: 48%;
  border: 2px solid hsl(var(--hue) 10% 35%);
  background: hsl(var(--hue) 10% 18%);
}
.live .scene {
  animation: drift 6s ease-in-out infinite alternate;
}
.snap .scene,
.fs:not(.live) .scene {
  filter: saturate(0.3) brightness(0.85);
}
@keyframes drift {
  to {
    transform: scale(1.03) translateX(-1%);
  }
}
.noise {
  position: absolute;
  inset: 0;
  opacity: 0.12;
  background: repeating-linear-gradient(0deg, #fff 0 1px, transparent 1px 3px);
  animation: scan 0.4s steps(3) infinite;
}
@keyframes scan {
  to {
    transform: translateY(3px);
  }
}
.osd {
  position: absolute;
  left: 8px;
  top: 6px;
  font: 12px monospace;
  text-shadow: 0 0 3px #000;
}
.badge {
  position: absolute;
  right: 8px;
  top: 6px;
  font-size: 11px;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 4px;
  background: rgba(0, 0, 0, 0.55);
  display: flex;
  align-items: center;
  gap: 4px;
}
.badge .dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #ef5350;
  animation: blink 1s infinite;
}
.badge.snap {
  font-weight: 400;
  color: #ccc;
}
@keyframes blink {
  50% {
    opacity: 0.2;
  }
}
.alarmbadge {
  position: absolute;
  left: 50%;
  top: 40%;
  transform: translateX(-50%);
  background: #ef5350;
  font-size: 13px;
  font-weight: 700;
  padding: 2px 10px;
  border-radius: 4px;
  animation: blink 1s infinite;
}
.offline {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  color: #9e9e9e;
  font-size: 13px;
  background: repeating-linear-gradient(45deg, #1c1c1c 0 10px, #222 10px 20px);
}
</style>
