import { StyleSheet } from "react-native";

export const colors = {
  background: "#0E1A1B",
  card: "#16282A",
  text: "#F2F7F6",
  muted: "#9DB3B1",
  accent: "#2DD4A7",
  onAccent: "#04201A",
  good: "#2DD4A7",
  bad: "#FF8A7A",
  border: "#27403F",
};

export const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background, padding: 24, justifyContent: "center" },
  title: { color: colors.text, fontSize: 28, fontWeight: "700", marginBottom: 8 },
  body: { color: colors.muted, fontSize: 16, lineHeight: 22, marginBottom: 20 },
  label: { color: colors.muted, fontSize: 14, marginBottom: 6 },
  input: {
    backgroundColor: colors.card,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: 12,
    color: colors.text,
    fontSize: 17,
    paddingHorizontal: 14,
    paddingVertical: 14,
    marginBottom: 16,
  },
  button: {
    backgroundColor: colors.accent,
    borderRadius: 16,
    paddingVertical: 18,
    alignItems: "center",
    marginTop: 4,
  },
  buttonText: { color: colors.onAccent, fontSize: 19, fontWeight: "700" },
  big: { paddingVertical: 36, borderRadius: 24, marginVertical: 20 },
  bigText: { fontSize: 28 },
  quiet: { paddingVertical: 14, alignItems: "center", marginTop: 8 },
  quietText: { color: colors.muted, fontSize: 16 },
  error: { color: colors.bad, fontSize: 15, marginBottom: 12 },
  card: { backgroundColor: colors.card, borderRadius: 20, padding: 24, marginVertical: 16 },
  result: { fontSize: 24, fontWeight: "700", marginBottom: 6 },
});
