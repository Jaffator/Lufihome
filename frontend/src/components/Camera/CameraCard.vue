<template>
  <!------------ Cameras card (variant A from #9): carousel, one live camera at a time ----------->
  <v-container v-if="list.length" class="pa-1 mt-0 mb-1" fluid style="width: 100%">
    <v-card color="grey-darken-3" elevation="1" max-width="500" class="pa-0">
      <template v-slot:title>
        <!-- same size as the other cards' titles; the cctv glyph sits high, so it moves up less -->
        <v-icon class="ml-n1 mt-n1" icon="mdi-cctv" size="30"></v-icon>
        <span class="ml-2">Kamery</span>
      </template>
      <div class="px-3 pb-3">
        <v-window v-model="index" :touch="list.length > 1">
          <v-window-item v-for="(camera, i) in list" :key="camera.CameraID" :value="i">
            <CameraView :camera="camera" :active="i === index && pageVisible" @refresh="refresh" />
            <CameraGuard :camera="camera" />
          </v-window-item>
        </v-window>
        <div v-if="list.length > 1" class="d-flex justify-center mt-1">
          <v-btn
            v-for="(camera, i) in list"
            :key="camera.CameraID"
            size="x-small"
            variant="text"
            density="comfortable"
            :icon="dotIcon(camera, i === index)"
            :aria-label="camera.Name + (camera.online ? '' : ' (offline)')"
            @click="index = i"
          ></v-btn>
        </div>
      </div>
    </v-card>
  </v-container>
</template>

<script>
import CameraView from "./CameraView.vue";
import CameraGuard from "./CameraGuard.vue";
import { keepSelection } from "./carousel.mjs";

const REFRESH_MS = 60000; // online/offline state while the page is shown

export default {
  components: { CameraView, CameraGuard },
  data() {
    return {
      index: 0,
      pageVisible: document.visibilityState !== "hidden",
    };
  },
  computed: {
    list() {
      return this.$store.state.cameras.list;
    },
  },
  watch: {
    list(newList, oldList) {
      this.index = keepSelection(oldList, newList, this.index);
    },
  },
  mounted() {
    document.addEventListener("visibilitychange", this.onVisibility);
    this.refresh();
    this.timer = setInterval(() => {
      if (this.pageVisible) this.refresh();
    }, REFRESH_MS);
  },
  beforeUnmount() {
    document.removeEventListener("visibilitychange", this.onVisibility);
    clearInterval(this.timer);
  },
  methods: {
    // offline = dashed dot (#9); red stays for a camera in alarm (#16/#17)
    dotIcon(camera, selected) {
      if (!camera.online) return selected ? "mdi-circle-slice-8" : "mdi-circle-off-outline";
      return selected ? "mdi-circle" : "mdi-circle-outline";
    },
    refresh() {
      this.$store.dispatch("cameras/fetch");
    },
    onVisibility() {
      // hidden page: CameraView closes its stream; shown again: reopen
      this.pageVisible = document.visibilityState !== "hidden";
      if (this.pageVisible) this.refresh();
    },
  },
};
</script>
