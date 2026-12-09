<template>
  <!------------ Cameras in Setting (issue #15) ----------->
  <Dialog v-model="infoDialog" :dialogtext="infoText" :color="infoOk"></Dialog>

  <v-container class="pa-1">
    <v-card max-width="550">
      <v-data-table :headers="headers" :items="cameras" items-per-page="5" no-data-text="Zatím žádná kamera">
        <template v-slot:top>
          <v-toolbar flat color="indigo-darken-4">
            <v-icon class="ml-3" icon="mdi-cctv"></v-icon>
            <v-toolbar-title>Kamery</v-toolbar-title>
            <v-btn color="grey-lighten-1" @click="newCamera">Nová kamera</v-btn>
          </v-toolbar>
        </template>
        <template v-slot:item.zones="{ item }">
          {{ zoneNames(item.AreaIDs) }}
        </template>
        <template v-slot:item.actions="{ item }">
          <v-icon size="small" class="ml-2" aria-label="Upravit" @click="editCamera(item)"> mdi-pencil </v-icon>
          <v-icon size="small" class="ml-2" aria-label="Smazat" @click="askDelete(item)"> mdi-delete </v-icon>
        </template>
      </v-data-table>

      <!--------------- Tapo (TP-Link cloud) account, once for all cameras --------------->
      <v-card-text class="pt-2">
        <div class="text-subtitle-2 mb-1">Účet TP-Link (Tapo)</div>
        <div class="text-caption text-grey mb-2">
          Heslo k účtu Tapo (cloud) pro ovládání alarmu kamer. {{ tapoPasswordSet ? "Uloženo." : "Zatím neuloženo." }}
        </div>
        <div class="d-flex align-center ga-2">
          <v-text-field v-model="tapoPassword" type="password" density="compact" hide-details label="Nové heslo" autocomplete="new-password"></v-text-field>
          <v-btn variant="tonal" :disabled="!tapoPassword" @click="saveTapoPassword">Uložit</v-btn>
        </div>
      </v-card-text>
    </v-card>
  </v-container>

  <!--------------- New/Edit camera dialog --------------->
  <v-dialog v-model="dialog" max-width="500px">
    <v-card>
      <v-card-title>
        <span class="text-h5">{{ edited.CameraID ? "Upravit kameru" : "Nová kamera" }}</span>
      </v-card-title>
      <v-card-text>
        <v-text-field v-model="edited.Name" label="Název" maxlength="50"></v-text-field>
        <v-text-field v-model="edited.Host" label="Adresa (pevná IP)" placeholder="192.168.0.50" hint="Bez http:// a portu" persistent-hint></v-text-field>
        <v-text-field v-model="edited.User" label="Účet kamery – jméno" class="mt-2" autocomplete="off"></v-text-field>
        <v-text-field
          v-model="edited.Password"
          type="password"
          label="Účet kamery – heslo"
          autocomplete="new-password"
          :hint="edited.CameraID ? 'Prázdné = beze změny' : 'Účet kamery z aplikace Tapo (ne účet TP-Link)'"
          persistent-hint
        ></v-text-field>
        <v-select v-model="edited.AreaIDs" class="mt-2" :items="areas" item-title="AreaName" item-value="AreaID" label="Zóny" multiple chips closable-chips></v-select>
        <div class="text-caption text-grey">Kamera dostane čidlo „{{ edited.Name || "…" }} – pohyb“ v těchto zónách.</div>
        <v-alert v-if="testResult" class="mt-3" density="compact" :type="testResult.ok ? 'success' : 'error'" variant="tonal">{{ testResult.msg }}</v-alert>
      </v-card-text>
      <v-card-actions>
        <v-btn variant="text" prepend-icon="mdi-lan-check" :loading="testing" @click="testConnection">Otestovat</v-btn>
        <v-spacer></v-spacer>
        <v-btn color="blue-darken-1" variant="text" @click="dialog = false">Zrušit</v-btn>
        <v-btn color="blue-darken-1" variant="text" :loading="saving" @click="save">Uložit</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>

  <!--------------- Delete dialog --------------->
  <v-dialog v-model="dialogDelete" max-width="500px">
    <v-card>
      <v-card-title class="text-subtitle-2">Smazat kameru „{{ toDelete && toDelete.Name }}“ i s jejím čidlem pohybu?</v-card-title>
      <v-card-actions>
        <v-spacer></v-spacer>
        <v-btn color="blue-darken-1" variant="text" @click="dialogDelete = false">Zrušit</v-btn>
        <v-btn color="red-lighten-1" variant="text" @click="deleteConfirm">Smazat</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script>
import axios from "axios";
import Dialog from "../../components/Dialog.vue";

const EMPTY = { CameraID: null, Name: "", Host: "", User: "", Password: "", AreaIDs: [] };

export default {
  emits: ["camerasChanged"],
  components: { Dialog },
  data: () => ({
    headers: [
      { title: "Název", key: "Name", sortable: false },
      { title: "Adresa", key: "Host", sortable: false },
      { title: "Zóny", key: "zones", sortable: false },
      { title: "", key: "actions", sortable: false, width: "80px" },
    ],
    cameras: [],
    areas: [],
    tapoPasswordSet: false,
    tapoPassword: "",
    dialog: false,
    dialogDelete: false,
    edited: { ...EMPTY },
    toDelete: null,
    testing: false,
    testResult: null,
    saving: false,
    infoDialog: false,
    infoText: "",
    infoOk: true,
  }),
  created() {
    this.load();
  },
  methods: {
    info(text, ok) {
      this.infoText = text;
      this.infoOk = ok;
      this.infoDialog = true;
    },
    errorText(error) {
      return (error.response && error.response.data && error.response.data.msg) || String(error);
    },
    load() {
      axios
        .get("/cameras/setting")
        .then((r) => {
          this.cameras = r.data.cameras;
          this.tapoPasswordSet = r.data.tapoPasswordSet;
        })
        .catch((e) => this.info(this.errorText(e), false));
      axios
        .get("/getAreas")
        .then((r) => (this.areas = r.data))
        .catch((e) => this.info(this.errorText(e), false));
    },
    zoneNames(ids) {
      return this.areas
        .filter((a) => ids.includes(a.AreaID))
        .map((a) => a.AreaName)
        .join(", ");
    },
    newCamera() {
      this.edited = { ...EMPTY, AreaIDs: [] };
      this.testResult = null;
      this.dialog = true;
    },
    editCamera(item) {
      this.edited = { CameraID: item.CameraID, Name: item.Name, Host: item.Host, User: item.User, Password: "", AreaIDs: [...item.AreaIDs] };
      this.testResult = null;
      this.dialog = true;
    },
    testConnection() {
      this.testing = true;
      this.testResult = null;
      axios
        .post("/cameras/test", this.edited)
        .then((r) => (this.testResult = r.data))
        .catch((e) => (this.testResult = { ok: false, msg: this.errorText(e) }))
        .finally(() => (this.testing = false));
    },
    save() {
      this.saving = true;
      const url = this.edited.CameraID ? "/cameras/update" : "/cameras/new";
      axios
        .post(url, this.edited)
        .then((r) => {
          this.dialog = false;
          this.load();
          this.$emit("camerasChanged");
          this.info(r.data.warning || r.data.msg, !r.data.warning);
        })
        .catch((e) => this.info(this.errorText(e), false))
        .finally(() => (this.saving = false));
    },
    askDelete(item) {
      this.toDelete = item;
      this.dialogDelete = true;
    },
    deleteConfirm() {
      axios
        .post("/cameras/delete", { CameraID: this.toDelete.CameraID })
        .then((r) => {
          this.load();
          this.$emit("camerasChanged");
          this.info(r.data.warning || r.data.msg, !r.data.warning);
        })
        .catch((e) => this.info(this.errorText(e), false))
        .finally(() => (this.dialogDelete = false));
    },
    saveTapoPassword() {
      axios
        .post("/cameras/tapoAccount", { Password: this.tapoPassword })
        .then((r) => {
          this.tapoPassword = "";
          this.tapoPasswordSet = true;
          this.info(r.data.msg, true);
        })
        .catch((e) => this.info(this.errorText(e), false));
    },
  },
};
</script>
