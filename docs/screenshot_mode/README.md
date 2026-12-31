# Screenshot mode

A debug-only way to run the app on an audio **file** instead of the microphone. It exists because the
iPad simulator had no usable microphone input (Core Audio reported 0 Hz, error -10868), and App Store
Connect wants 13-inch iPad screenshots (2064 x 2752 or 2048 x 2732). It is compiled out of Release builds
(`#if DEBUG`), so nothing of it ships.

## Where the code is

- `musikey/musikey Shared/ScreenshotMode/ScreenshotAudio.swift`: reads the launch arguments, loads the file.
- A small `#if DEBUG` block in `musikey/musikey Shared/KeyPipeline.swift` (`start`, `startFromFile`, `stop`).
- The audio: `MarketplaceSubmission/Music/Minuet-G-Major-BWV-Anh-114-first40s.wav` (first 40 s of the
  open-license recording next to it, converted to mono WAV with
  `ffmpeg -i Minuet-G-Major-BWV-Anh-114.ogv -vn -t 40 -ac 1 -ar 44100 -c:a pcm_s16le <out>.wav`).

## How to use it

1. In Xcode, choose the shared scheme **musikey Screenshots** (it is `musikey` plus launch arguments, so the
   normal `musikey` scheme is never edited). Its arguments, under Edit Scheme, Run, Arguments:
   - `-demo-audio <path to the WAV>` (enabled),
   - `-demo-start 0` (disabled; enable it and change the number to skip into the piece),
   - `-autolisten` (disabled; enable it to start without a tap).
2. Choose the **iPad Pro 13-inch (M5)** simulator and run (Cmd-R). The scheme uses the Debug configuration.
3. Press Listen (or the center of the circle). The analyzer is fed the file in real time, so the countdown
   and the circle behave as with a microphone. Take the screenshots with the Simulator's screenshot button
   (saved to the Desktop).
4. Switch back to the `musikey` scheme for normal runs.

The simulator can read the file because it shares the Mac's file system. A physical device cannot.

## Caveat

The result shown is the real analysis of that recording, but it does not exercise the microphone path. Use
it for screenshots, not for testing the audio capture.
