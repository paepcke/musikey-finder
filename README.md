# musikey-finder
Apple watch centered identification of tonal keys in music. Will use server as extension for accuracy increases.

## Status
Stage 1 (watch only): the app listens through the watch microphone for 20 seconds, builds a pitch-class
histogram, and scores it against three published key-profile sets (Krumhansl-Kessler, Temperley,
Aarden-Essen). The consensus key, the runner-up, and how many profile sets agree are shown live; when
the sets disagree or the fit is poor the app says "unsure". Every session is logged (console, a .tsv
file, and a summary on the watch). Not yet done: tuning estimation, bass handling, smoothing for
modulations, the server-side second opinion.

## Layout
```
musikey/                    Xcode project (watchOS 26.6+, Swift Testing)
  musikey Watch App/        app sources: ChromaAnalyzer, KeyDetector, KeyPipeline, KeyFinderModel, ContentView
  musikey Watch AppTests/   unit tests (synthetic chord progressions, no microphone needed)
tools/                      Python reference implementation of the pipeline (musikey_ref.py),
                            synthetic check, and the log evaluator
  data/                     logged listening sessions (.tsv) and sessions.csv: songs, reference keys, URLs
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
python tools/check_key_pipeline.py     # synthetic chords; exits non-zero if any key is wrong
python tools/evaluate_logs.py          # re-score the logged sessions in tools/data against their reference keys
```
See `tools/data/README.md` for how to add a new session.

See `docs/DESIGN.md` for the design.
