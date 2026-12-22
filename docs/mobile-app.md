# The phone app: tap to check in

Members hold their phone to an NFC tag at the entrance. The GymFlow Check-in app opens on a
screen with one **Check in** button. The first time, they sign in with the email and password
they already use for the gym; after that the phone stays signed in.

The app lives in `mobile/` (Expo, React Native, TypeScript). The server side is
`app/modules/mobile` and `app/api/v1/mobile.py`.

## How it works

1. Staff open **Settings > Gate tags**, pick a branch and create a tag. The page shows a link such
   as `gymflow://tap?c=gft_...` **once**. Only the code's hash is kept.
2. Staff write that link to an NFC tag as a URL record (any NFC writer app; NTAG213 or better).
3. A member taps the tag (or scans its QR code in the app). The app opens with the code, asks to sign in if needed, and shows
   **Check in**. The server looks up the tag (this gives the gym and branch), finds the signed-in
   person's member record in that gym, and calls the one check-in rule (ADR 7) with source `nfc`.
4. The answer is one of: checked in, already checked in (a repeat tap inside the duplicate
   window), or not checked in with the reason (membership ended, branch not active, outside
   hours). A phone never overrides a refusal.

## What the phone is allowed to do

The sign-in returns a token (`gma_...`) that is kept in the phone's secure storage and stored
hashed on the server. It works for four routes only: `/app/me`, `/app/check-in`, `/app/sign-out`
and the sign-in itself. It cannot read the member portal, billing or anything else.

* Valid for 90 days, then the member signs in again.
* Stops working when the password changes, the account is deactivated, the member signs out, or
  the account signs in on a sixth phone (the oldest phone is dropped).
* Sign-in uses the same password check and lockout as the website.
* Taps are rate limited per phone and per tag. Tags and tokens are never written to logs.

## Known limits (read before going live)

* **A copied tag can be used from anywhere.** The tag is a fixed code, so someone who reads it
  with their phone can check in without being at the gym. Mitigation today: keep the tag out of
  sight, staff see `nfc` visits, and a tag can be retired and replaced in seconds. Later: NTAG 424
  DNA tags (a different code on every tap) and a location check.
* **iPhones do not open apps from a custom link on a tag.** iOS only opens an app from an https
  universal link on a domain you own, which needs an `apple-app-site-association` file and the
  associated-domains setting. Until then iPhone members open the app and press **Scan the tag**.
  Android opens the app straight from a tap. (Set `NFC_TAG_LINK` on the server to an https
  address once that exists.)
* The check-in is always confirmed with a button. It is not automatic.
* **QR code option.** The Gate tags page also shows a printable QR code for the same link. In the
  app, **Scan QR code** opens the camera and the visit is recorded with source `qr`. A photo of
  the QR can be copied just like the tag, so the same risk applies; retire a tag to invalidate
  both its tap and its QR. Needs the camera permission, so rebuild the app after pulling this.
* Not tested here against a real phone or tag; see the checklist below.

## Building and running the app

NFC does not work in Expo Go, so the app needs a development build.

```
cd mobile
npm install
npx eas-cli build --profile development --platform android   # cloud build, no Android Studio
```

For now the app uses the local backend: `http://localhost:8010` (set in `mobile/src/config.ts` and
the development profile of `mobile/eas.json`). With the phone on USB, run
`adb reverse tcp:8010 tcp:8010` so it reaches your computer. Change `EXPO_PUBLIC_API_URL` for a
real server later.

`docker-compose.yml` publishes the API on `127.0.0.1` only, which is why `adb reverse` is used
instead of a Wi-Fi address. iOS builds also need an Apple developer account with the NFC
capability, and a domain for universal links before a tag can open the app.

On Android a tap is delivered as an NDEF discovery for `gymflow://tap`, which `app.json` and
`plugins/with-nfc-tap.js` register (checked in a generated manifest, not on a phone). A tag can
also carry an Android Application Record for `com.gymflow.checkin` to guarantee the app opens.

## First test on a real phone

1. Create a tag in Settings > Gate tags and write the link to a blank NFC tag.
2. Install the development build, tap the tag: the app should open and ask to sign in.
3. Sign in as a member with an active membership, press Check in: the Today list should show the
   visit with source `nfc`.
4. Tap again: "Already checked in". Retire the tag in Settings and tap: "tag not recognised".
5. Change the member's password on the website: the phone should ask to sign in again.
