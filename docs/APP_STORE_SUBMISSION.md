# App Store submission playbook (musikey)

What we learned submitting musikey 1.0 on 2026-12-31. App Store Connect's rules change, so treat every size
below as "what the upload box said on that day" and re-read the grey help text under each box.

All commands assume the project root is the working directory.

## Before archiving

1. Run the normal `musikey` scheme on a real iPhone, iPad and watch, press Listen with music playing, and get an
   answer on each. (The `musikey Screenshots` scheme skips the microphone path, so it proves nothing about it.)
2. Commit everything, then tag: `git tag -a v1.0 -m "musikey 1.0, build 1"`. Push with `git push` and
   `git push origin v1.0`.
3. Raise `CURRENT_PROJECT_VERSION` for every new upload of the same `MARKETING_VERSION`. Apple refuses a build
   number it has already seen.
4. The project sets `ITSAppUsesNonExemptEncryption = NO` on both app targets (no export-compliance question).
5. Deployment targets: iPhone/iPad 26.6, watch 26.6. The iOS 27 audio APIs are behind `#available`, so older
   systems use the earlier calls. A higher target hides the app from devices that have not updated (an iPad on
   26.6.2 was listed as "Incompatible" until we lowered it).

## Archive and upload (Xcode)

- Scheme `musikey` (not `musikey Screenshots`), destination **Any iOS Device (arm64)**.
- Product, Archive. In the Organizer: Distribute App, App Store Connect, Upload.
- The watch app is embedded and runs independently, so one archive covers both. Release builds compile out the
  screenshot code (`#if DEBUG`).
- Wait for the "processing" email, then pick the build under **Build** on the version page. An empty Build
  section means Apple has no binary yet.

## Screenshots (App Previews and Screenshots tab)

Each tab is its own display class with its own sizes. PNG or JPEG, **no alpha channel** (flatten with
`Image.open(f).convert("RGB").save(f)` in Pillow).

| Tab | Size accepted | Taken with |
|---|---|---|
| iPhone with Dynamic Island (medium display) | 1179x2556, 1206x2622 (and landscape) | iPhone 18 Pro Max simulator gives 1320x2868; scaled to 1206x2622 (same aspect ratio) |
| iPhone Duo | 1398x2034, 2007x2853 (and landscape) | not needed for us; do not drop iPhone shots here |
| iPad 13" | 2064x2752, 2048x2732, 2752x2064, 2732x2048 | iPad Pro 13-inch (M5) simulator |
| Apple Watch Series 6 | 368x448 | real watch screen captures |

Photos of a wrist, or video frames, are not screenshots. Our final files are in `MarketplaceSubmission/Screenshots`
(`iphone_*_1206x2622.png`, `ipad_*.png`, `watch_*.png`).

### Screenshots without a microphone: screenshot mode

The iPad simulator gave the app no microphone input (Core Audio reported 0 Hz, error -10868), and
resetting the macOS microphone permission (`tccutil reset Microphone`) did not help. So the app has a debug-only mode that analyzes an audio file
instead: choose the scheme **musikey Screenshots**, pick the simulator, run, press Listen, and use the Simulator's
screenshot button (saved to the Desktop). Details: `docs/screenshot_mode/README.md`.

## Header and Search Results tab (optional)

Creative assets, not screenshots. One universal image serves both placements: **5244x2950 PNG, no alpha**.
The header crops it to 21:9 (3840x1646) and the search card to 3:2, both centered, so keep logo, text and the
main picture inside the middle ~84% of the width and ~76% of the height. They show on iOS 27 / iPadOS 27 and
later only. Ours: `MarketplaceSubmission/CreativeAssets/musikey_header_universal_5244x2950.png`.

## App previews (videos), if we do them

- 15 to 30 seconds, 30 fps at most, H.264, stereo AAC, under 500 MB, up to 3 per display class.
- iPhone medium display: 886x1920 or 1920x886. Our first cut was 66 seconds, so it was refused ("duration
  is invalid").
- The watch video was refused for its extension (`.mp4`) and was 90 seconds long, at 1080x1920. Check the
  Apple Watch tab's size line first. `ffmpeg -i in.mp4 -c copy out.m4v` changes the container without re-encoding.
- We skipped previews for 1.0 and put the demo URL in the support URL, the marketing URL and the reviewer notes.

## Reviewer notes and the rest of the page

- The App Review Notes field is text only (no upload). Say that the app needs music playing near the microphone,
  that no login is needed, and give the demo video URL.
- Marketing URL: the web page with the demos. Support URL and privacy-policy URL are also needed.
- App Privacy: "Data Not Collected" applies only while the app sends nothing off the device and keeps no
  recordings. Re-check it whenever that changes.
- Age rating, pricing and category must all be filled in before "Add for Review".

## After submitting

Push the tag, and note the build number you submitted. If Apple rejects, paste their message into a new chat in
the project and we work from that.
