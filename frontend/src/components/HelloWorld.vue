<script>
import { ref } from 'vue'
import Chart from './Chart.vue';

export default {
  components: { Chart },
  data() {
    return {
      start: false,
      variable_value: 10,
      data: [],
    };
  },
  watch: {
    start(newState, oldState){
      if (newState == true){
        console.log("true")
        this.random_data()
      }else{
        console.log("false")
      }
    }
  },
  methods: {

    sleep(ms){
      return new Promise(resolve => setTimeout(resolve, ms))
    },
    async random_data(){
      while(this.start == true){
        this.variable_value = Math.floor(Math.random() * 25) + 12;
        this.data = [
          { x: "2021-11-06 23:39:30", y: 21.5 },
          { x: "2021-11-06 23:39:30", y: 23.0 },
          { x: "2024-12-09T12:00:00Z", y: 18 },
          { x: "2024-12-09T13:00:00Z", y: 16.5 },
          { x: "2024-12-09T14:00:00Z", y: 15.0 },
          { x: "2024-12-09T15:00:00Z", y: this.variable_value },
          { x: "2024-12-09T16:00:00Z", y: 22.5 },
          { x: "2024-12-09T17:00:00Z", y: 23.0 },
          { x: "2024-12-09T18:00:00Z", y: 18 },
          { x: "2024-12-09T19:00:00Z", y: 16.5 },
          { x: "2024-12-09T20:00:00Z", y: 15.0 },
          { x: "2024-12-09T21:00:00Z", y: 21.8 },
            ],
        await this.sleep(1000)
      }
    },
  },
};

</script>

<template>
  {{ data }}
  {{ start }}
  {{ variable_value }}

  <v-btn color="primary" @click="this.start = !this.start">start</v-btn>


   <Chart :chart-data="data" />


</template>

<style>

</style>
