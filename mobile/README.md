# GymFlow Check-in (phone app)

Members tap their phone on the gate tag, press **Check in**. See [../docs/mobile-app.md](../docs/mobile-app.md).

```
npm install
npm run typecheck
npm test
```

The app talks to the local backend at `http://localhost:8010` (`docker compose up`). With the phone
plugged in over USB (or an emulator), run `adb reverse tcp:8010 tcp:8010` so the phone's
`localhost:8010` reaches your computer. Override with `EXPO_PUBLIC_API_URL`. NFC needs a
development build, not Expo Go.
