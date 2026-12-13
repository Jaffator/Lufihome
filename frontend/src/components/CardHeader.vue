<template>
  <!-- Title row of a Dashboard card, as the Home Alarm card has it: icon + title on the left,
       optional buttons (default slot) on the right. Same height with or without buttons. -->
  <div class="card-header d-flex mt-1">
    <div class="d-flex align-center ml-2">
      <v-icon :icon="icon" :color="color" size="30"></v-icon>
      <span class="text-subtitle-3 ml-1">{{ title }}</span>
    </div>
    <div class="d-flex align-center ml-auto">
      <slot></slot>
    </div>
  </div>
</template>

<script>
export default {
  props: {
    icon: { type: String, required: true },
    title: { type: String, required: true },
    color: { type: String, default: undefined },
  },
};
</script>

<style scoped>
.card-header {
  min-height: 48px; /* the height of the settings button in the Home Alarm card */
}
</style>
