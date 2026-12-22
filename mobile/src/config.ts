/**
 * Where the GymFlow server is. By default the local backend on port 8010, reached through
 * `adb reverse tcp:8010 tcp:8010` (works for a USB phone and the emulator, and needs no change to
 * the Docker setup). Set EXPO_PUBLIC_API_URL to point somewhere else.
 */
export const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8010").replace(/\/$/, "");
