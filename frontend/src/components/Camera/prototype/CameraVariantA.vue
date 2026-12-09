<template>
  <!-- PROTOTYPE — throwaway (Wayfinder #9). A: živá karta na Dashboardu, obraz běží hned (ztlumeně), víc kamer = listování. -->
  <v-container class="pa-1 mt-0 mb-1" fluid>
    <v-card color="grey-darken-3" elevation="1" max-width="500" class="pa-0">
      <template v-slot:title>
        <v-icon class="ml-n1 mt-n2" icon="mdi-cctv" size="28"></v-icon>
        <span class="text-subtitle-1 ml-2">Kamery</span>
      </template>
      <v-window v-model="idx" show-arrows="hover">
        <v-window-item v-for="cam in list" :key="cam.id">
          <div class="px-3">
            <FakeStream :cam="cam" live>
              <div class="overlay d-flex align-center">
                <span class="text-body-2 font-weight-bold">{{ cam.name }}</span>
                <v-spacer></v-spacer>
                <v-btn size="small" variant="text" :icon="sound ? 'mdi-volume-high' : 'mdi-volume-off'" @click="sound = !sound"></v-btn>
                <v-btn size="small" variant="text" icon="mdi-fullscreen"></v-btn>
              </div>
            </FakeStream>
          </div>
          <div class="d-flex align-center px-3 py-2">
            <CamStatus :cam="cam" />
            <v-spacer></v-spacer>
            <v-switch :disabled="!cam.online" :model-value="guarding(cam)" @update:model-value="toggleGuard(cam)" color="amber" density="compact" hide-details inset></v-switch>
          </div>
        </v-window-item>
      </v-window>
      <div v-if="list.length > 1" class="d-flex justify-center ga-2 pb-2">
        <span v-for="(c, i) in list" :key="c.id" class="dot" :class="{ on: i === idx, off: !c.online, alarm: c.alarm }" @click="idx = i"></span>
      </div>
    </v-card>
  </v-container>
</template>

<script>
import FakeStream from "./FakeStream.vue";
import CamStatus from "./CamStatus.vue";
import { guarding, toggleGuard } from "./fakeCameras";
export default {
  props: { list: Array },
  components: { FakeStream, CamStatus },
  data: () => ({ idx: 0, sound: false }),
  methods: { guarding, toggleGuard },
};
</script>

<style scoped>
.overlay {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  padding: 0 4px 0 8px;
  background: linear-gradient(transparent, rgba(0, 0, 0, 0.7));
}
.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #616161;
  cursor: pointer;
}
.dot.on {
  background: #fff;
}
.dot.off {
  outline: 1px dashed #9e9e9e;
  background: transparent;
}
.dot.alarm {
  background: #ef5350;
}
</style>
