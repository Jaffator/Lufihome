<template>
  <EditAccount />
  <PushDevices />
</template>

<script>
import { defineComponent } from "vue";

// Components
import EditAccount from "../components/EditAccount/EditAccount.vue";
import PushDevices from "../components/EditAccount/PushDevices.vue";

export default defineComponent({
  components: {
    EditAccount,
    PushDevices,
  },
});
</script>
