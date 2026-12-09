<template>
  <!-- PROTOTYPE — throwaway (Wayfinder #9). D: žádná karta "Kamery" — kamery patří k zónám (jako čidla, #7); u zóny malé snímky, klepnutí = živě. -->
  <v-container class="pa-1 mt-0 mb-1" fluid>
    <v-card color="grey-darken-3" elevation="1" max-width="500" class="pa-0">
      <template v-slot:title>
        <v-icon class="ml-n1 mt-n2" icon="mdi-home-floor-g" size="28"></v-icon>
        <span class="text-subtitle-1 ml-2">Zóny a kamery</span>
      </template>
      <div v-for="zone in zones" :key="zone.name" class="zone px-3 py-2" :class="{ alarm: zone.cams.some((c) => c.alarm) }">
        <div class="d-flex align-center">
          <span class="text-body-1">{{ zone.name }}</span>
          <v-chip class="ml-2" size="x-small" variant="tonal" :color="zone.armed ? 'green-lighten-1' : 'grey'">{{ zone.armed ? "zastřežena" : "nezastřežena" }}</v-chip>
        </div>
        <div class="d-flex ga-2 mt-2 flex-wrap">
          <div v-for="cam in zone.cams" :key="cam.id" class="cam">
            <div class="thumb" @click="cam.online && (open = cam)">
              <FakeStream :cam="cam" />
            </div>
            <div class="d-flex align-center mt-1">
              <span class="text-caption">{{ cam.name }}</span>
              <v-spacer></v-spacer>
              <v-btn
                :disabled="!cam.online"
                size="x-small"
                variant="tonal"
                :color="guarding(cam) ? 'amber' : undefined"
                :prepend-icon="guarding(cam) ? 'mdi-shield-check' : 'mdi-shield-off-outline'"
                @click="toggleGuard(cam)"
              >
                {{ guarding(cam) ? "hlídá" : "nehlídá" }}{{ cam.manual !== null ? "*" : "" }}
              </v-btn>
            </div>
          </div>
          <div v-if="!zone.cams.length" class="text-caption text-grey">bez kamery</div>
        </div>
      </div>
      <div class="text-caption text-grey px-3 pb-2">* ručně přepnuto, do dalšího zastřežení/odstřežení</div>
    </v-card>
    <PlayerDialog :cam="open" @close="open = null" />
  </v-container>
</template>

<script>
import FakeStream from "./FakeStream.vue";
import PlayerDialog from "./PlayerDialog.vue";
import { guarding, toggleGuard } from "./fakeCameras";
export default {
  props: { list: Array },
  components: { FakeStream, PlayerDialog },
  data: () => ({ open: null }),
  computed: {
    zones() {
      return ["Dům", "Garáž", "Zahrada"].map((name) => {
        const cams = this.list.filter((c) => c.zone === name);
        return { name, cams, armed: name === "Garáž" };
      });
    },
  },
  methods: { guarding, toggleGuard },
};
</script>

<style scoped>
.cam {
  width: calc(50% - 4px);
  min-width: 140px;
}
.thumb {
  cursor: pointer;
}
.thumb :deep(.osd),
.thumb :deep(.badge) {
  display: none;
}
.thumb :deep(.alarmbadge) {
  font-size: 10px;
  top: 6px;
  padding: 0 4px;
}
.zone + .zone {
  border-top: 1px solid #4a4a4a;
}
.zone.alarm {
  background: rgba(239, 83, 80, 0.12);
}
</style>
