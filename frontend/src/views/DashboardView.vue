<template>
  <!-- Begin Page Content -->
  <!-- PROTOTYPE — throwaway (Wayfinder #9): camera variants, only with ?variant= in a dev build -->
  <v-container v-if="protoVariant === 'C' && $route.query.page === 'cams'" class="pa-0">
    <CameraVariantC :list="protoCams" />
  </v-container>
  <v-container v-else class="pa-0">
    <AlarmCard />
    <component v-if="protoVariant" :is="'CameraVariant' + protoVariant" :list="protoCams" />
    <GarageGateCard />
    <TempContainer />
    <SensorCard />
  </v-container>
  <PrototypeSwitcher v-if="protoVariant" :names="protoNames" />
</template>

<script>
import AlarmCard from "../components/Alarm/AlarmCard.vue";
import TempContainer from "../components/Temp/TempContainer.vue";
import SensorCard from "../components/SensorCard/SensorCard.vue";
import GarageGateCard from "../components/GarageGateCard/GarageGateCard.vue";
// PROTOTYPE — throwaway (Wayfinder #9)
import { isPrototype } from "../prototype/mockBackend";
import PrototypeSwitcher from "../prototype/PrototypeSwitcher.vue";
import CameraVariantA from "../components/Camera/prototype/CameraVariantA.vue";
import CameraVariantB from "../components/Camera/prototype/CameraVariantB.vue";
import CameraVariantC from "../components/Camera/prototype/CameraVariantC.vue";
import CameraVariantD from "../components/Camera/prototype/CameraVariantD.vue";
import { visibleCams } from "../components/Camera/prototype/fakeCameras";

export default {
  components: {
    AlarmCard,
    SensorCard,
    GarageGateCard,
    TempContainer,
    PrototypeSwitcher,
    CameraVariantA,
    CameraVariantB,
    CameraVariantC,
    CameraVariantD,
  },
  computed: {
    protoVariant() {
      return isPrototype ? this.$route.query.variant || "A" : null;
    },
    protoCams() {
      return visibleCams(Number(this.$route.query.cams || 3), !!this.$route.query.alarm);
    },
    protoNames() {
      return { A: "Živá karta na Dashboardu", B: "Snímek, živě po klepnutí", C: "Vlastní stránka Kamery", D: "Kamery u zón" };
    },
  },
  data() {
    return {
      data: [
        { x: "2021-11-06 23:39:30", y: 21.5 },
        { x: "2021-11-06 23:39:30", y: 23.0 },
        { x: "2024-12-09T12:00:00Z", y: 18 },
        { x: "2024-12-09T13:00:00Z", y: 16.5 },
        { x: "2024-12-09T14:00:00Z", y: 15.0 },
        { x: "2024-12-09T15:00:00Z", y: 16 },
        { x: "2024-12-09T16:00:00Z", y: 22.5 },
        { x: "2024-12-09T17:00:00Z", y: 23.0 },
        { x: "2024-12-09T18:00:00Z", y: 18 },
        { x: "2024-12-09T19:00:00Z", y: 16.5 },
        { x: "2024-12-09T20:00:00Z", y: 15.0 },
        { x: "2024-12-09T21:00:00Z", y: 21.8 },
      ],
    };
  },
};
</script>

<style>
.offcanvas {
  transition: 0.5s;
}
</style>
