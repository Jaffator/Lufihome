<template>
  <!-- PROTOTYPE — throwaway (Wayfinder #9). Fullscreen live player used by variants B and D. -->
  <v-dialog :model-value="!!cam" @update:model-value="$emit('close')" fullscreen transition="dialog-bottom-transition">
    <v-card v-if="cam" color="black" class="d-flex flex-column">
      <div class="d-flex align-center pa-2">
        <v-btn icon="mdi-arrow-left" variant="text" @click="$emit('close')"></v-btn>
        <div class="ml-1">
          <div class="text-subtitle-1">{{ cam.name }}</div>
          <div class="text-caption text-grey">zóna {{ cam.zone }} · {{ cam.zoneArmed ? "zastřežena" : "nezastřežena" }}</div>
        </div>
      </div>
      <div class="flex-grow-1 d-flex align-center px-0">
        <FakeStream :cam="cam" live />
      </div>
      <div class="pa-4 pb-16">
        <CamStatus :cam="cam" />
        <div class="d-flex ga-2 mt-3">
          <v-btn :disabled="!cam.online" :prepend-icon="sound ? 'mdi-volume-high' : 'mdi-volume-off'" variant="tonal" @click="sound = !sound">{{ sound ? "Zvuk zap." : "Zvuk vyp." }}</v-btn>
          <v-btn :disabled="!cam.online" :color="guarding(cam) ? 'amber' : undefined" :prepend-icon="guarding(cam) ? 'mdi-shield-check' : 'mdi-shield-off-outline'" variant="tonal" @click="toggleGuard(cam)">
            {{ guarding(cam) ? "Hlídá" : "Nehlídá" }}
          </v-btn>
        </div>
        <div class="text-caption text-grey mt-2" v-if="cam.manual !== null">Ručně přepnuto — platí do dalšího zastřežení/odstřežení zóny.</div>
      </div>
    </v-card>
  </v-dialog>
</template>

<script>
import FakeStream from "./FakeStream.vue";
import CamStatus from "./CamStatus.vue";
import { guarding, toggleGuard } from "./fakeCameras";
export default {
  props: { cam: Object },
  emits: ["close"],
  components: { FakeStream, CamStatus },
  data: () => ({ sound: false }),
  methods: { guarding, toggleGuard },
};
</script>
