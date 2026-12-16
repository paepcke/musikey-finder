# server (planned)

Analysis service for the Vultr instance. Not implemented yet.

Intended shape: a small HTTPS endpoint that accepts a ~15 s mono clip from the watch, runs a stronger
key detector (for example Essentia's key extractor, or madmom's CNN key model), and returns the best key,
the runner-up and a confidence. Clips are deleted after analysis. Requests carry a bearer token.
