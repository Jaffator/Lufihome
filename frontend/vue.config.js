const { defineConfig } = require("@vue/cli-service");
module.exports = defineConfig({
  pwa: {
    // the logo's sources are public/img/icons/*.svg; scripts/make-icons.sh renders the PNGs
    name: "LufiHome",
    // status and navigation bars of the installed app: the dark header colour, not the logo green
    themeColor: "#212529",
    msTileColor: "#0F8A4A",
    // ?v=2 on the icon links: browsers cache favicons hard, a new URL makes them fetch the new logo
    assetsVersion: "2",
    iconPaths: {
      faviconSVG: "img/icons/lufihome.svg",
      favicon32: "img/icons/favicon-32x32.png",
      favicon16: "img/icons/favicon-16x16.png",
      appleTouchIcon: "img/icons/apple-touch-icon-180x180.png",
      maskIcon: "img/icons/safari-pinned-tab.svg",
      msTileImage: "img/icons/msapplication-icon-144x144.png",
    },
    manifestOptions: {
      short_name: "LufiHome",
      start_url: "/",
      display: "standalone",
      background_color: "#0F8A4A", // splash screen: the logo's green, so its tile shows no edge
      icons: [
        { src: "/img/icons/android-chrome-192x192.png", sizes: "192x192", type: "image/png" },
        { src: "/img/icons/android-chrome-512x512.png", sizes: "512x512", type: "image/png" },
        { src: "/img/icons/android-chrome-maskable-192x192.png", sizes: "192x192", type: "image/png", purpose: "maskable" },
        { src: "/img/icons/android-chrome-maskable-512x512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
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
