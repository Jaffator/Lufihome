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
    workboxOptions: {
      skipWaiting: true,
    },
  },
  transpileDependencies: true,
  pluginOptions: {
    vuetify: {
      // https://github.com/vuetifyjs/vuetify-loader/tree/next/packages/vuetify-loader
    },
  },
});
