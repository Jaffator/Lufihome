<template>
  <!-- PROTOTYPE — throwaway. Floating variant switcher; never rendered in production builds. -->
  <div v-if="enabled" class="proto-bar">
    <button @click="step(-1)" title="předchozí (←)">‹</button>
    <span class="label">{{ current }} — {{ names[current] }}</span>
    <button @click="step(1)" title="další (→)">›</button>
    <span class="sep"></span>
    <button v-for="n in [1, 3]" :key="n" :class="{ on: cams === n }" @click="set({ cams: n })">{{ n }} kam.</button>
    <button :class="{ on: alarm, red: alarm }" @click="set({ alarm: alarm ? undefined : 1 })">poplach</button>
  </div>
</template>

<script>
export default {
  props: { names: Object },
  computed: {
    enabled() {
      return process.env.NODE_ENV !== "production";
    },
    keys() {
      return Object.keys(this.names);
    },
    current() {
      return this.$route.query.variant || this.keys[0];
    },
    cams() {
      return Number(this.$route.query.cams || 3);
    },
    alarm() {
      return !!this.$route.query.alarm;
    },
  },
  mounted() {
    this.onKey = (e) => {
      if (e.target.closest("input, textarea, [contenteditable]")) return;
      if (e.key === "ArrowLeft") this.step(-1);
      if (e.key === "ArrowRight") this.step(1);
    };
    window.addEventListener("keydown", this.onKey);
  },
  unmounted() {
    window.removeEventListener("keydown", this.onKey);
  },
  methods: {
    set(patch) {
      const query = { ...this.$route.query, ...patch };
      Object.keys(query).forEach((k) => query[k] === undefined && delete query[k]);
      this.$router.replace({ query });
    },
    step(d) {
      const i = (this.keys.indexOf(this.current) + d + this.keys.length) % this.keys.length;
      this.set({ variant: this.keys[i], page: undefined });
    },
  },
};
</script>

<style scoped>
.proto-bar {
  position: fixed;
  bottom: 14px;
  left: 0;
  right: 0;
  margin: 0 auto;
  width: fit-content;
  z-index: 3000;
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
  background: #fde047;
  color: #111;
  font: 600 12px system-ui, sans-serif;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.5);
  white-space: nowrap;
  max-width: 96vw;
  flex-wrap: wrap;
  justify-content: center;
  border-radius: 16px;
}
.label {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}
button {
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  padding: 2px 7px;
  border-radius: 999px;
  cursor: pointer;
}
button:first-child,
button:nth-child(3) {
  font-size: 18px;
  line-height: 1;
}
button.on {
  background: #111;
  color: #fde047;
}
button.red.on {
  background: #c62828;
  color: #fff;
}
.sep {
  width: 1px;
  height: 16px;
  background: rgba(0, 0, 0, 0.3);
  margin: 0 2px;
}
</style>
