<template>
  <!-- One log of all events (#19): alarms with their snapshots, filter Poplachy / Vše.
       /events?alarm=<id> (the alarm notification) opens the alarm's detail. -->
  <v-container class="pa-1 mt-n1" fluid style="width: 100%">
    <v-card color="grey-darken-3" elevation="5" max-width="500" class="pa-1">
      <CardHeader icon="mdi-format-list-bulleted" title="Události">
        <v-btn-toggle v-model="filter" mandatory density="compact" variant="outlined" divided class="mr-1" @update:model-value="load">
          <v-btn value="alarms" size="small">Poplachy</v-btn>
          <v-btn value="all" size="small">Vše</v-btn>
        </v-btn-toggle>
      </CardHeader>
      <v-row dense class="px-2 mt-1" align="end">
        <v-col cols="5">
          <span class="text-caption">Od</span>
          <VueDatePicker v-model="startDate" format="dd.MM.yyyy" :enable-time-picker="false" auto-apply :teleport="true" position="left"></VueDatePicker>
        </v-col>
        <v-col cols="5">
          <span class="text-caption">Do</span>
          <VueDatePicker v-model="endDate" format="dd.MM.yyyy" :enable-time-picker="false" auto-apply :teleport="true" position="left"></VueDatePicker>
        </v-col>
        <v-col cols="2">
          <v-btn color="#5865f2" size="small" block @click="load">Zobrazit</v-btn>
        </v-col>
      </v-row>

      <v-list bg-color="transparent" density="compact" class="mt-1">
        <div v-if="!loading && !rows.length" class="text-body-2 text-grey px-3 py-2">Žádné události v tomto období</div>
        <v-list-item
          v-for="row in rows"
          :key="row.AlarmEventID"
          class="px-2"
          :link="row.view.alarm"
          @click="row.view.alarm && openAlarm(row.AlarmEventID)"
        >
          <template v-slot:prepend>
            <v-icon :icon="row.view.icon" :color="row.view.color" class="mr-n4"></v-icon>
          </template>
          <v-list-item-title class="text-body-2 font-weight-medium">{{ row.view.title }}</v-list-item-title>
          <v-list-item-subtitle class="text-caption">
            {{ shortTime(row.TimeStamp) }}<span v-if="row.view.subtitle"> · {{ row.view.subtitle }}</span>
          </v-list-item-subtitle>
          <template v-if="row.FirstSnapshot" v-slot:append>
            <div class="thumb-wrap">
              <img class="thumb" :src="snapshot(row.FirstSnapshot)" alt="" loading="lazy" />
              <span class="thumb-count">📷 {{ row.Snapshots }}</span>
            </div>
          </template>
        </v-list-item>
      </v-list>
    </v-card>
  </v-container>

  <!---------- alarm detail: zone, sensor/camera, time, snapshots by camera ---------->
  <v-dialog :model-value="alarmID !== null" max-width="700" scrollable @update:model-value="(open) => !open && closeAlarm()">
    <v-card color="grey-darken-3">
      <v-card-title class="d-flex align-center">
        <v-icon icon="mdi-alarm-light" color="red" class="mr-2"></v-icon>
        <span v-if="detail">Poplach – {{ detail.event.AreaName }}</span>
        <span v-else>Poplach</span>
        <v-spacer></v-spacer>
        <v-btn icon="mdi-close" variant="text" size="small" aria-label="Zavřít" @click="closeAlarm"></v-btn>
      </v-card-title>
      <v-card-text>
        <div v-if="detailError" class="text-body-2">{{ detailError }}</div>
        <v-progress-circular v-else-if="!detail" indeterminate></v-progress-circular>
        <template v-else>
          <div class="text-body-2 mb-3">{{ detail.event.SensorName }} · {{ shortTime(detail.event.TimeStamp) }}</div>
          <div v-if="!detail.cameras.length" class="text-body-2 text-grey">K tomuto poplachu nejsou žádné snímky.</div>
          <div v-for="camera in detail.cameras" :key="camera.CameraID" class="mb-3">
            <div class="text-subtitle-2 mb-1">{{ camera.Name }}</div>
            <div class="gallery">
              <template v-for="snap in camera.snapshots" :key="snap.Seq">
                <button v-if="snap.Id" type="button" class="shot" :aria-label="`${camera.Name}, snímek ${snap.Seq}`" @click="fullscreen = snapshot(snap.Id)">
                  <img :src="snapshot(snap.Id)" alt="" />
                  <span class="shot-time">{{ shortTime(snap.TakenAt).split(" ").pop() }}</span>
                </button>
                <div v-else class="shot missing text-caption">{{ missingText(camera.Name) }}</div>
              </template>
            </div>
          </div>
        </template>
      </v-card-text>
    </v-card>
  </v-dialog>

  <v-dialog :model-value="fullscreen !== null" fullscreen @update:model-value="(open) => !open && (fullscreen = null)">
    <div class="full" @click="fullscreen = null">
      <img :src="fullscreen" alt="Snímek z kamery" />
      <v-btn class="full-close" icon="mdi-close" variant="flat" aria-label="Zavřít" @click="fullscreen = null"></v-btn>
    </div>
  </v-dialog>

  <!---------- show snackbar message if new alarm event it's available ---------->
  <v-snackbar v-model="snackbar" :timeout="3000" color="deep-purple-accent-4" elevation="24">
    {{ text }}
    <template v-slot:actions>
      <v-btn color="yellow" variant="text" @click="snackbar = false">Zavřít</v-btn>
    </template>
  </v-snackbar>
</template>

<script>
import axios from "axios";
import VueDatePicker from "@vuepic/vue-datepicker";
import "@vuepic/vue-datepicker/dist/main.css";
import CardHeader from "../components/CardHeader.vue";
import { describeEvent, shortTime, snapshotUrl, missingText, isoDay } from "../components/Events/eventsLogic.mjs";

export default {
  components: { VueDatePicker, CardHeader },
  data() {
    return {
      startDate: new Date(),
      endDate: new Date(),
      filter: "alarms",
      rows: [],
      loading: false,
      detail: null,
      detailError: "",
      fullscreen: null,
      snackbar: false,
      text: "",
    };
  },
  computed: {
    alarmID() {
      const id = Number(this.$route.query.alarm);
      return Number.isInteger(id) && id > 0 ? id : null;
    },
  },
  watch: {
    alarmID: {
      immediate: true,
      handler(id) {
        if (id !== null) this.loadAlarm(id);
      },
    },
  },
  mounted() {
    const unread = this.$store.state.events.alarmEvent;
    if (unread && unread.msgcount) {
      // unread alarms and alerts: show their days, every kind
      this.endDate = new Date(unread.latestDate);
      this.startDate = new Date(unread.oldestDate);
      this.filter = "all";
      this.text = `Nové události: ${unread.msgcount}`;
      this.snackbar = true;
      this.deleteUnreadAlarmMsg();
    }
    this.load();
  },
  methods: {
    shortTime,
    missingText,
    snapshot(id) {
      return snapshotUrl(id, axios.defaults.baseURL || "/api");
    },
    async load() {
      this.loading = true;
      try {
        const params = { from: isoDay(this.startDate), to: isoDay(this.endDate), filter: this.filter };
        const response = await axios.get("/events", { params });
        this.rows = response.data.map((row) => ({ ...row, view: describeEvent(row) }));
      } catch (error) {
        console.error("events failed", error);
        this.rows = [];
      } finally {
        this.loading = false;
      }
    },
    async loadAlarm(id) {
      this.detail = null;
      this.detailError = "";
      try {
        const response = await axios.get(`/events/alarm/${id}`);
        if (this.alarmID === id) this.detail = response.data;
      } catch (error) {
        this.detailError = error.response && error.response.status === 404 ? "Poplach nenalezen." : "Poplach se nepodařilo načíst.";
      }
    },
    openAlarm(id) {
      this.$router.push({ query: { ...this.$route.query, alarm: String(id) } });
    },
    closeAlarm() {
      const query = { ...this.$route.query };
      delete query.alarm;
      this.$router.replace({ query });
      this.detail = null;
    },
    async deleteUnreadAlarmMsg() {
      try {
        const username = this.$store.state.auth.user["username"];
        const response = await axios.post("/system/deleteUnreadAlarmMsg", { username: username });
        if (response.status == 200) {
          this.$store.commit("events/updateAlarmEvent", { msgcount: 0, latestDate: new Date(), oldestDate: new Date() });
        }
      } catch (error) {
        console.error("something failed", error);
      }
    },
  },
};
</script>

<style scoped>
.thumb-wrap {
  position: relative;
  width: 72px;
  height: 40px;
  border-radius: 4px;
  overflow: hidden;
  background: #111;
}
.thumb {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.thumb-count {
  position: absolute;
  right: 2px;
  bottom: 1px;
  font-size: 10px;
  line-height: 1.2;
  padding: 0 3px;
  border-radius: 3px;
  background: rgba(0, 0, 0, 0.65);
  color: #fff;
}
.gallery {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 6px;
}
.shot {
  position: relative;
  aspect-ratio: 16 / 9;
  border-radius: 4px;
  overflow: hidden;
  background: #111;
  padding: 0;
  border: 0;
  cursor: zoom-in;
}
.shot img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.shot-time {
  position: absolute;
  left: 3px;
  bottom: 2px;
  font-size: 10px;
  padding: 0 3px;
  border-radius: 3px;
  background: rgba(0, 0, 0, 0.65);
  color: #fff;
}
.missing {
  cursor: default;
  display: flex;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 4px;
  color: #bdbdbd;
  background: repeating-linear-gradient(45deg, #1b1b1b 0 10px, #262626 10px 20px);
}
.full {
  position: relative;
  width: 100%;
  height: 100%;
  background: #000;
  display: flex;
  align-items: center;
  justify-content: center;
}
.full img {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
}
.full-close {
  position: absolute;
  top: 12px;
  right: 12px;
}
</style>

<style>
.v-btn--size-small {
  --v-btn-height: 30px;
}

.dp__input {
  font-size: 12px;
  line-height: 12px;
}
.dp--clear-btn {
  display: none !important;
}
</style>
