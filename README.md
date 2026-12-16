# musikey-finder
Apple watch centered identification of tonal keys in music. Will use server as extension for accuracy increases.

## Status
Stage 1 (watch only): the app listens through the watch microphone for 20 seconds, builds a pitch-class
histogram, and matches it against the 24 Krumhansl-Kessler key profiles. The best key, the runner-up, and
the correlation margin are shown live. Not yet done: tuning estimation, smoothing for modulations,
the server-side second opinion.

## Layout
```
musikey/                    Xcode project (watchOS 26.6+, Swift Testing)
  musikey Watch App/        app sources: ChromaAnalyzer, KeyDetector, KeyPipeline, KeyFinderModel, ContentView
  musikey Watch AppTests/   unit tests (synthetic chord progressions, no microphone needed)
tools/                      Python reference implementation of the pipeline
server/                     (planned) analysis service on the Vultr instance
docs/                       design notes
```

## Build and test (watch app)
Open `musikey/musikey.xcodeproj` in Xcode 27.3 or later, pick a watchOS 27.3 simulator, then Run (⌘R) or
Test (⌘U). The simulator listens through the Mac's microphone. For the real watch, enable Developer Mode on
the iPhone and the watch first.

## Python tools
From the repository root, with the `musikey-finder` conda environment active:
```
pip install -e .
python tools/check_key_pipeline.py
```
This runs the NumPy port of the key-detection pipeline on synthetic chord progressions and exits non-zero
if any key is detected wrongly.

See `docs/DESIGN.md` for the design.
