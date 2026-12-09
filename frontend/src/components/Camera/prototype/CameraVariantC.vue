<template>
  <!-- PROTOTYPE — throwaway (Wayfinder #9). C: na Dashboardu jen souhrnný pruh; kamery mají vlastní stránku s mřížkou živých obrazů. -->
  <v-container v-if="!page" class="pa-1 mt-0 mb-1" fluid>
    <v-card color="grey-darken-3" elevation="1" max-width="500" class="pa-3 d-flex align-center" :class="{ alarm: anyAlarm }" @click="go(true)">
      <v-icon icon="mdi-cctv" size="28"></v-icon>
      <div class="ml-3">
        <div class="text-subtitle-1">Kamery</div>
        <div class="text-caption text-grey-lighten-1">
          {{ online }}/{{ list.length }} online · hlídá {{ guardingCount }}<span v-if="anyAlarm" class="text-red-lighten-1 font-weight-bold"> · POPLACH</span>
        </div>
      </div>
      <v-spacer></v-spacer>
      <v-icon icon="mdi-chevron-right"></v-icon>
    </v-card>
  </v-container>

  <v-container v-else class="pa-2" fluid>
    <div class="d-flex align-center mb-2">
      <v-btn icon="mdi-arrow-left" variant="text" color="white" @click="go(false)"></v-btn>
      <span class="text-h6 ml-1 text-white">Kamery</span>
    </div>
    <v-row dense>
      <v-col v-for="cam in list" :key="cam.id" cols="12" md="6" xl="4">
        <v-card color="grey-darken-3" class="pa-2">
          <FakeStream :cam="cam" :live="playing[cam.id] !== false" />
          <div class="d-flex align-center mt-2">
            <div>
              <div class="text-body-1">{{ cam.name }} <span class="text-caption text-grey">· zóna {{ cam.zone }}</span></div>
              <CamStatus :cam="cam" />
            </div>
            <v-spacer></v-spacer>
            <v-btn :disabled="!cam.online" size="small" variant="text" :icon="sound === cam.id ? 'mdi-volume-high' : 'mdi-volume-off'" @click="sound = sound === cam.id ? null : cam.id"></v-btn>
            <v-btn :disabled="!cam.online" size="small" variant="text" :icon="playing[cam.id] === false ? 'mdi-play' : 'mdi-pause'" @click="playing[cam.id] = playing[cam.id] === false"></v-btn>
            <v-switch :disabled="!cam.online" :model-value="guarding(cam)" @update:model-value="toggleGuard(cam)" color="amber" density="compact" hide-details inset class="flex-grow-0 ml-1"></v-switch>
          </div>
        </v-card>
      </v-col>
    </v-row>
    <div class="text-caption text-grey mt-2">Zvuk hraje vždy jen z jedné kamery. Přepínač vpravo = alarm kamery ručně (do dalšího zastřežení/odstřežení).</div>
  </v-container>
</template>

<script>
import FakeStream from "./FakeStream.vue";
import CamStatus from "./CamStatus.vue";
import { guarding, toggleGuard } from "./fakeCameras";
export default {
  props: { list: Array },
  components: { FakeStream, CamStatus },
  data: () => ({ sound: null, playing: {} }),
  computed: {
    page() {
      return this.$route.query.page === "cams";
    },
    online() {
      return this.list.filter((c) => c.online).length;
    },
    guardingCount() {
      return this.list.filter((c) => c.online && guarding(c)).length;
    },
    anyAlarm() {
      return this.list.some((c) => c.alarm);
    },
  },
  methods: {
    guarding,
    toggleGuard,
    go(open) {
      const query = { ...this.$route.query };
      if (open) query.page = "cams";
      else delete query.page;
      this.$router.push({ query });
    },
  },
};
</script>

<style scoped>
.alarm {
  outline: 2px solid #ef5350;
}
</style>
