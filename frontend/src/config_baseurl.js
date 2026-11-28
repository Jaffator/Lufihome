const config = {
  development: {
    baseURL: "http://192.168.0.107:5000/api/", // Adresa API pro vývoj
  },
  production: {
    baseURL: "https://www.lufihome.cz/api/", // Adresa API pro produkci
  },
};

// Export aktuální konfigurace podle prostředí
export default config[process.env.NODE_ENV || "development"];
