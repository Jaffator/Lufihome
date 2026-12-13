<template>
  <!-- Under the picture (variant A from #9): hlídá / nehlídá (+ ručně), the manual switch (#16), last motion (#17) -->
  <div class="d-flex align-center pt-2">
    <div class="d-flex flex-wrap ga-1 align-center">
      <v-chip
        size="x-small"
        variant="tonal"
        :color="camera.guarding ? 'amber' : 'grey'"
        :prepend-icon="camera.guarding ? 'mdi-shield-check' : 'mdi-shield-off-outline'"
      >
        {{ camera.guarding ? "hlídá" : "nehlídá" }}<span v-if="camera.manual">&nbsp;· ručně</span>
      </v-chip>
      <v-chip v-if="camera.guardFailed" size="x-small" variant="tonal" color="red-lighten-1" prepend-icon="mdi-alert-outline">
        alarm kamery nenastaven
      </v-chip>
    </div>
    <v-spacer></v-spacer>
    <v-switch
      :model-value="camera.guarding"
      :loading="saving"
      color="amber"
      density="compact"
      hide-details
      inset
      :aria-label="camera.guarding ? 'Kamera hlídá — vypnout' : 'Kamera nehlídá — zapnout'"
      @update:model-value="toggle"
    ></v-switch>
  </div>
  <div v-if="camera.manual" class="text-caption text-grey">Ručně přepnuto — platí do dalšího zastřežení nebo odstřežení zóny.</div>
  <div class="text-caption text-grey d-flex align-center ga-1">
    <v-icon size="x-small" icon="mdi-motion-sensor"></v-icon>{{ motionText }}
  </div>
</template>

<script>
import axios from "axios";
import { lastMotionText } from "./lastMotion.mjs";

export default {
  props: {
    camera: { type: Object, required: true }, // {CameraID, online, guarding, manual, guardFailed, lastMotion}
  },
  data() {
    return { saving: false };
  },
  computed: {
    motionText() {
      return lastMotionText(this.camera.lastMotion);
    },
  },
  methods: {
    async toggle(guard) {
      this.saving = true;
      try {
        await axios.post("/cameras/guard", { CameraID: this.camera.CameraID, Guard: !!guard });
      } catch (error) {
        console.error("cameras/guard failed", error);
      } finally {
        this.saving = false;
        // the server broadcasts too; reload here so a failed switch snaps back
        this.$store.dispatch("cameras/fetch");
      }
    },
  },
};
</script>
