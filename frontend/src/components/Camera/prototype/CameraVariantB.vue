<template>
  <!-- PROTOTYPE — throwaway (Wayfinder #9). B: kompaktní seznam na Dashboardu se snímkem; živý obraz + zvuk až po klepnutí (šetří data). -->
  <v-container class="pa-1 mt-0 mb-1" fluid>
    <v-card color="grey-darken-3" elevation="1" max-width="500" class="pa-0">
      <template v-slot:title>
        <v-icon class="ml-n1 mt-n2" icon="mdi-cctv" size="28"></v-icon>
        <span class="text-subtitle-1 ml-2">Kamery</span>
      </template>
      <div v-for="cam in list" :key="cam.id" class="camrow d-flex align-center px-3 py-2" :class="{ alarm: cam.alarm }">
        <div class="thumb" @click="cam.online && (open = cam)">
          <FakeStream :cam="cam" />
          <v-icon v-if="cam.online" class="play" icon="mdi-play-circle" size="30"></v-icon>
        </div>
        <div class="ml-3 flex-grow-1">
          <div class="text-body-1">{{ cam.name }}</div>
          <CamStatus :cam="cam" compact />
        </div>
        <v-switch :disabled="!cam.online" :model-value="guarding(cam)" @update:model-value="toggleGuard(cam)" color="amber" density="compact" hide-details inset class="flex-grow-0"></v-switch>
      </div>
      <div class="pb-2"></div>
    </v-card>
    <PlayerDialog :cam="open" @close="open = null" />
  </v-container>
</template>

<script>
import FakeStream from "./FakeStream.vue";
import CamStatus from "./CamStatus.vue";
import PlayerDialog from "./PlayerDialog.vue";
import { guarding, toggleGuard } from "./fakeCameras";
export default {
  props: { list: Array },
  components: { FakeStream, CamStatus, PlayerDialog },
  data: () => ({ open: null }),
  methods: { guarding, toggleGuard },
};
</script>

<style scoped>
.thumb {
  position: relative;
  width: 120px;
  flex: none;
  cursor: pointer;
}
.thumb :deep(.osd),
.thumb :deep(.badge) {
  display: none;
}
.thumb :deep(.offline div) {
  font-size: 10px;
  text-align: center;
}
.thumb :deep(.alarmbadge) {
  font-size: 9px;
  padding: 0 4px;
  top: 6px;
}
.play {
  position: absolute;
  left: 50%;
  top: 50%;
  transform: translate(-50%, -50%);
  opacity: 0.85;
}
.camrow + .camrow {
  border-top: 1px solid #4a4a4a;
}
.camrow.alarm {
  background: rgba(239, 83, 80, 0.12);
}
</style>
