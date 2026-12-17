# Listening-session data

`sessions.csv` is the index: one row per song, with its reference key, where that key came from, the
playback URL, how the song was played, and the name of the log file (if any).

`reference_status` is `user-stated` (Andreas told us the key) or `unverified-claim` (e.g. a key
suggested by another AI that nobody has checked). Only `user-stated` rows count in the score.

`musikey-*.tsv` are the raw session logs written by the app: time, top-3 keys, the voting columns
(newer logs) and the 12-bin pitch-class histogram. Do not edit them. Their column names `h_C` ... `h_B`
are the histogram, with `s` for sharp (`Cs` = C♯).

## Adding a session
1. Play the song and run a session in the simulator. The Xcode console prints `[musikey] log file: <path>`.
2. Copy that `.tsv` file into this folder.
3. Add a row to `sessions.csv` (leave `log_file` empty for songs that have no log yet).
4. From the repository root: `python tools/evaluate_logs.py` (add `--timeline` to see the estimate evolve).
