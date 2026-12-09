<template>
  <!-- PROTOTYPE — throwaway (Wayfinder #9). Status chips: online, hlídá/nehlídá (+ ručně), poslední pohyb. -->
  <div class="d-flex flex-wrap ga-1 align-center">
    <v-chip size="x-small" :color="cam.online ? 'green-accent-3' : 'grey'" variant="tonal" :prepend-icon="cam.online ? 'mdi-circle' : 'mdi-circle-outline'">{{ cam.online ? "online" : "offline" }}</v-chip>
    <v-chip size="x-small" :color="guarding(cam) ? 'amber' : 'grey'" variant="tonal" :prepend-icon="guarding(cam) ? 'mdi-shield-check' : 'mdi-shield-off-outline'">
      {{ guarding(cam) ? "hlídá" : "nehlídá" }}<span v-if="cam.manual !== null">&nbsp;· ručně</span>
    </v-chip>
    <v-chip v-if="!compact" size="x-small" variant="text" prepend-icon="mdi-motion-sensor">pohyb {{ cam.lastMotion }}</v-chip>
  </div>
</template>

<script>
import { guarding } from "./fakeCameras";
export default {
  props: { cam: Object, compact: Boolean },
  methods: { guarding },
};
</script>
