import { CameraView, useCameraPermissions } from "expo-camera";
import { useRef } from "react";
import { Pressable, Text, View } from "react-native";
import { parseTapLink } from "./links";
import { colors, styles } from "./theme";

/** Full-screen camera that waits for a GymFlow gate QR code. Anything else is ignored. */
export function QrScanner(props: { onCode: (code: string) => void; onCancel: () => void }) {
  const [permission, requestPermission] = useCameraPermissions();
  const done = useRef(false);

  if (!permission) return <View style={styles.screen} />;
  if (!permission.granted) {
    return (
      <View style={styles.screen}>
        <Text style={styles.title}>Camera needed</Text>
        <Text style={styles.body}>Allow the camera to scan the QR code at the gym entrance.</Text>
        <Pressable accessibilityRole="button" style={styles.button} onPress={() => void requestPermission()}>
          <Text style={styles.buttonText}>Allow camera</Text>
        </Pressable>
        <Pressable accessibilityRole="button" style={styles.quiet} onPress={props.onCancel}>
          <Text style={styles.quietText}>Cancel</Text>
        </Pressable>
      </View>
    );
  }
  return (
    <View style={{ flex: 1, backgroundColor: colors.background }}>
      <CameraView
        style={{ flex: 1 }}
        facing="back"
        barcodeScannerSettings={{ barcodeTypes: ["qr"] }}
        onBarcodeScanned={({ data }) => {
          const code = parseTapLink(data);
          if (!code || done.current) return;
          done.current = true; // one scan is enough; the camera keeps firing while it closes
          props.onCode(code);
        }}
      />
      <View style={{ padding: 24 }}>
        <Text style={styles.body}>Point the camera at the QR code at the entrance.</Text>
        <Pressable accessibilityRole="button" style={styles.quiet} onPress={props.onCancel}>
          <Text style={styles.quietText}>Cancel</Text>
        </Pressable>
      </View>
    </View>
  );
}
