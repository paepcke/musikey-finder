# iOS, iPadOS and watchOS development: lessons from musikey

Written 2026-12-31, after musikey 1.0 went to App Review. Companion to `APP_STORE_SUBMISSION.md` (the marketplace steps). This file covers the engineering and workflow lessons that carry over to the next iPhone/iPad/Watch project. For pairing details and the algorithm history see `DESIGN.md`.

Setup at the time: Xcode 27.3 on macOS Tahoe (Mac "sparky"), iPhone, iPad M5 11" (iPadOS 26.6.2), Apple Watch SE 3. Bundle IDs `com.dresl.musikey` and `com.dresl.musikey.watchkitapp`.

## 1. Project structure

- One project, two app targets: the iPhone/iPad app (`musikey`) and the watch app (`musikey Watch App`). The watch app is embedded in the iPhone app and runs independently.
- Put shared logic in a shared folder (`musikey Shared/`) that both targets use: the audio pipeline, the key detector, the circle-of-fifths view. UI that differs per device stays per target.
- Xcode 27 uses folder-based target membership. Adding a file to a shared folder is enough; no per-file membership clicking.
- The project file is `musikey.xcodeproj/project.xcproj`. It looks like JSON but has trailing commas, so Python's `json` can't parse it. Single-line edits by hand (a build setting, a deployment target) are safe and show up cleanly in `git diff`. Check the count of the key you changed afterwards (`grep -c`).
- Shared schemes live in `xcshareddata/xcschemes/` and are committed.

## 2. Deployment target: set it to what real devices run

- Xcode lists a paired device as "Incompatible" when its OS is older than the deployment target. The target was 27.3 (the SDK default) while the real iPad ran iPadOS 26.6.2, so the iPad never appeared as a destination.
- Fix: lower `IPHONEOS_DEPLOYMENT_TARGET` (here to 26.6; the watch target was already 26.6). This is one line in `project.xcproj`.
- Check the target against your own devices at project creation, not when you first try to run on hardware.

## 3. New OS audio APIs need fallbacks

- iOS/watchOS 27 added `AVAudioSession.activate()`, `deactivate(options:completionHandler:)` and `AVAudioNode.installAudioTap`. Use them behind `#available(iOS 27.0, watchOS 27.0, *)` and keep the old `setActive` and `installTap` as the fallback branch.
- Lowering the deployment target (section 2) means the fallback path is what runs on iOS 26.x. It ran correctly on the iPad, but test both paths if you can.
- `KeyPipeline.start` is marked `@concurrent` so audio-session setup stays off the main thread.
- Create the `AVAudioEngine` inside `start()`, not once at property initialization. This did not fix the simulator problem (section 4) but is a sound pattern: a fresh engine per listening session.

## 4. The simulator may not give you a microphone

- Symptom: on the iPad simulator, error `-10868` on screen and `AURemoteIO ... failed -10851 ... 2 ch, 0 Hz` in the console. The simulator reported a 0 Hz input format.
- What was checked and did not help: the Mac input device (MacBook Pro Microphone), Xcode and Simulator absent from Privacy & Security > Microphone, `tccutil reset Microphone com.apple.dt.Xcode` and `com.apple.iphonesimulator` (no prompt appeared afterwards). Root cause never found.
- Practical rule: do microphone testing on real devices. Don't spend a day on the simulator input.
- For screenshots, use screenshot mode (section 5) instead.

## 5. Screenshot mode: feed audio from a file

- Debug-only (`#if DEBUG`) code path, in `musikey Shared/ScreenshotMode/ScreenshotAudio.swift` plus a branch at the top of `KeyPipeline.start`. Launch arguments: `-demo-audio <file>`, optional `-demo-start <seconds>`, plus the existing `-autolisten`.
- The file is read as mono Float samples and fed to the analyzer in 0.2 s chunks, paced in real time, so the UI behaves as if live.
- It runs on the simulator only (the simulator can read Mac paths; a physical device can't).
- It does not exercise the microphone path. Never treat a screenshot-mode run as a mic test.
- Use a separate shared scheme (`musikey Screenshots`) that carries the launch arguments, instead of editing the main scheme. This avoids forgetting to revert a scheme edit. Details: `docs/screenshot_mode/README.md`.
- Use open-license music for the demo file and keep it in the repo with its license note.

## 6. UI lessons

- **iPad is not a big iPhone.** A fixed-width layout looked lost on the iPad and the system light scheme gave a white background. Fix: a `GeometryReader` root, `.preferredColorScheme(.dark)`, circle size `max(240, min(width*0.7, height*0.42, 560))`, and text sizes scaled with `min(circleSide/240, 1.6)`. No hard width cap.
- **One interaction idea across devices.** The watch has the circle's center as the progress display and a tap target. The iPhone got the same: countdown ring in the center, tap to restart (`restart()` stops if listening, waits 300 ms, then starts). The labeled Listen/Stop button stays for discoverability, and the linear progress bar was dropped.
- **Music notation conventions matter.** Minor keys are lowercase on the circle's inner ring (`e`, not `E minor` or `E`), which is the theory convention for bare labels. Changing labels late means retaking screenshots and re-editing videos, so settle labels before any marketing assets.
- Accessibility labels on custom buttons ("Listen again from the start") cost one line each.

## 7. Real-device workflow

- **Watch pairing with Xcode is fragile.** What worked: turn the iPhone's Bluetooth off, then Xcode > Product > Destination > Manage Devices > "+" > Pair nearby device, then on the watch Settings > Privacy & Security > Developer Mode > "Pair with <Mac>". On 2026-12-28 the Mac's Wi-Fi also had to be off. Full account in `DESIGN.md`.
- After a stale provisioning-profile error, Clean Build Folder fixed it.
- Copy session logs from the watch with `xcrun devicectl device copy from --domain-type appDataContainer ...` (command in `DESIGN.md`).
- Rebuild and run on every device (iPhone, iPad, watch) before archiving. A change that is correct on one device (deployment target, audio path) can break another.
- Keep a written test log with the conditions of each run (file, phone recording, phone app, watch). See `docs/test_results/`.

## 8. Release hygiene (see the submission playbook for the full list)

- Set `INFOPLIST_KEY_ITSAppUsesNonExemptEncryption = NO` in every app target if the app uses no non-exempt encryption. It avoids the export-compliance question on every upload.
- Tag the release commit (`v1.0`) and push the tag.
- `UIFileSharingEnabled` and `LSSupportsOpeningDocumentsInPlace` are on for the iPhone target (so logs can be fetched). Decide before release whether they should ship.

## 9. Working with Claude on this kind of project

- Claude's sandbox had no Swift toolchain, so it could not compile. Every Swift change needed a build on the Mac; small, single-purpose changes keep that cheap.
- Hand-edited files (`web/musikey/index.html`) must be re-read before every edit and spliced, never regenerated.
- Git in the sandbox leaves stale `.lock` files that can't be deleted; they get moved aside as `.git/stale-*`. Andreas pushes himself since the sandbox has no SSH keys.
- Troubleshooting works best one step at a time: "tell me what to try, I report the result, then we discuss."
- Run instructions assume the project root as the working directory and the conda environment named like the repo root; Python dependencies go in `pyproject.toml`.

## 10. Checklist for the next iOS/watch project

1. Check device OS versions, then set deployment targets to match.
2. Put new-API calls behind `#available` with a fallback from day one.
3. Test the microphone (or any hardware input) on real devices only.
4. Build a file-fed debug mode and a separate scheme early, for screenshots and repeatable tests.
5. Lay out for iPad from the start (GeometryReader, scaled sizes).
6. Settle user-visible labels before making screenshots, videos or web pages.
7. Add the encryption key, tag the release, then follow `APP_STORE_SUBMISSION.md`.
