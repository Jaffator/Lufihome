const { defineConfig } = require("@vue/cli-service");
module.exports = defineConfig({
  pwa: {
    name: "Lufihome",
    themeColor: "#42b983",
    manifestOptions: {
      short_name: "Lufihome",
      start_url: "/",
      display: "standalone",
      icons: [
        {
          src: "/img/icons/lufihome_icon.png",
          sizes: "192x192",
          type: "image/png",
        },
        {
          src: "/img/icons/lufihome_icon.png",
          sizes: "512x512",
          type: "image/png",
        },
      ],
    },
    // own service worker with Web Push (issue #18); it calls skipWaiting itself
    workboxPluginMode: "InjectManifest",
    workboxOptions: {
      swSrc: "./src/service-worker.js",
    },
  },
  transpileDependencies: true,
  pluginOptions: {
    vuetify: {
      // https://github.com/vuetifyjs/vuetify-loader/tree/next/packages/vuetify-loader
    },
  },
});
