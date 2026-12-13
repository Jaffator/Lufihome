<template>
  <!-- Web Push on my devices (issue #18) -->
  <v-container class="pa-1">
    <v-card max-width="600" class="text-subtitle-2">
      <v-toolbar flat color="indigo-darken-4" density="compact">
        <v-icon class="ml-3" icon="mdi mdi-bell-ring"></v-icon>
        <v-toolbar-title>Notifikace na zařízeních</v-toolbar-title>
      </v-toolbar>
      <v-card-text class="pa-3">
        <!-- this device -->
        <div v-if="support.ok">
          <div v-if="thisDeviceListed" class="mb-2"><v-icon icon="mdi mdi-check" color="green" size="small"></v-icon> Toto zařízení notifikace dostává.</div>
          <v-btn v-else color="#5865f2" size="small" :loading="busy" prepend-icon="mdi mdi-bell-plus" @click="enable">Povolit notifikace na tomto zařízení</v-btn>
          <div v-if="denied" class="text-caption text-red-lighten-2 mt-1">Notifikace jsou v tomto prohlížeči zakázané. Povolte je v nastavení prohlížeče nebo telefonu.</div>
        </div>
        <v-alert v-else-if="support.reason == 'ios-home-screen'" type="info" variant="tonal" density="compact">
          Na iPhonu chodí notifikace jen do LufiHome přidaného na plochu (iOS 16.4 a novější): v Safari klepněte na
          <v-icon icon="mdi mdi-export-variant" size="small"></v-icon> Sdílet → <b>Přidat na plochu</b>, otevřete LufiHome z plochy a tady notifikace povolte.
        </v-alert>
        <v-alert v-else-if="support.reason == 'ios-too-old'" type="warning" variant="tonal" density="compact">Notifikace potřebují iOS 16.4 nebo novější.</v-alert>
        <v-alert v-else type="warning" variant="tonal" density="compact">Tento prohlížeč notifikace neumí.</v-alert>

        <!-- all my devices -->
        <v-list v-if="devices.length" density="compact" class="mt-2 bg-transparent">
          <v-list-item v-for="device in devices" :key="device.Id" class="px-0">
            <v-list-item-title>
              {{ device.DeviceName }}
              <v-chip v-if="device.Endpoint == endpoint" size="x-small" class="ml-1">toto zařízení</v-chip>
            </v-list-item-title>
            <v-list-item-subtitle>{{ lastDelivery(device) }}</v-list-item-subtitle>
            <template v-slot:append>
              <v-btn variant="text" size="small" color="red-lighten-1" @click="remove(device)">Odebrat</v-btn>
            </template>
          </v-list-item>
        </v-list>
        <div v-else class="text-caption mt-2">Zatím žádné zařízení.</div>
      </v-card-text>
      <v-card-actions v-if="devices.length">
        <v-spacer></v-spacer>
        <v-btn variant="text" size="small" prepend-icon="mdi mdi-send" :loading="testing" @click="sendTest">Poslat testovací notifikaci</v-btn>
      </v-card-actions>
    </v-card>
  </v-container>
  <v-snackbar v-model="snackbar" :timeout="4000" :color="snackbarColor">{{ snackbarText }}</v-snackbar>
</template>

<script>
import axios from "axios";
import * as webPush from "@/push/webPush";

export default {
  data: () => ({
    support: { ok: false },
    devices: [],
    endpoint: null,
    busy: false,
    testing: false,
    denied: false,
    snackbar: false,
    snackbarText: "",
    snackbarColor: "green",
  }),
  computed: {
    thisDeviceListed() {
      return !!this.endpoint && this.devices.some((d) => d.Endpoint == this.endpoint);
    },
  },
  async created() {
    this.support = webPush.support();
    this.denied = webPush.permission() == "denied";
    await this.load();
  },
  methods: {
    async load() {
      try {
        this.devices = (await axios.get("/push/devices")).data;
        this.endpoint = await webPush.currentEndpoint();
      } catch (error) {
        console.error("devices not loaded", error);
      }
    },
    async enable() {
      this.busy = true;
      try {
        this.endpoint = await webPush.enable();
        this.show("Notifikace na tomto zařízení povoleny", "green");
      } catch (error) {
        this.denied = webPush.permission() == "denied";
        this.show(error.response ? error.response.data.msg : error.message, "red");
      } finally {
        this.busy = false;
        await this.load();
      }
    },
    async remove(device) {
      try {
        if (device.Endpoint == this.endpoint) await webPush.disableThisDevice();
        await axios.post("/push/remove", { Id: device.Id });
      } catch (error) {
        this.show("Zařízení se nepodařilo odebrat", "red");
      }
      await this.load();
    },
    async sendTest() {
      this.testing = true;
      try {
        await axios.post("/push/test");
        this.show("Testovací notifikace odeslána", "green");
        setTimeout(this.load, 5000); // shows the new "naposledy doručeno"
      } catch (error) {
        this.show("Testovací notifikaci se nepodařilo odeslat", "red");
      } finally {
        this.testing = false;
      }
    },
    lastDelivery(device) {
      if (!device.LastSuccessAt) return "zatím nedoručeno";
      return "naposledy doručeno " + new Date(device.LastSuccessAt).toLocaleString("cs-CZ", { dateStyle: "short", timeStyle: "short" });
    },
    show(text, color) {
      this.snackbarText = text;
      this.snackbarColor = color;
      this.snackbar = true;
    },
  },
};
</script>
