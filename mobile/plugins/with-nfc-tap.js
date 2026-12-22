// Android hands a tapped tag's link to apps as NDEF_DISCOVERED, not VIEW. Expo's `intentFilters`
// setting would add an "android.intent.action." prefix to that name, so it is added here.
const { withAndroidManifest } = require("expo/config-plugins");

module.exports = function withNfcTap(config) {
  return withAndroidManifest(config, (config) => {
    const app = config.modResults.manifest.application[0];
    const activity = app.activity.find((a) => a.$["android:name"] === ".MainActivity");
    const filters = (activity["intent-filter"] ??= []);
    const action = "android.nfc.action.NDEF_DISCOVERED";
    const present = filters.some((f) => f.action?.some((a) => a.$["android:name"] === action));
    if (!present) {
      filters.push({
        action: [{ $: { "android:name": action } }],
        category: [{ $: { "android:name": "android.intent.category.DEFAULT" } }],
        data: [{ $: { "android:scheme": "gymflow", "android:host": "tap" } }],
      });
    }
    return config;
  });
};
