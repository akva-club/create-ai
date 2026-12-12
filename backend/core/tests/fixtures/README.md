# Audio fixtures

`silence.mp3` is 0.3 seconds of locally generated digital silence, encoded with
FFmpeg/libmp3lame via the separately installed `imageio-ffmpeg==0.6.0` tool.
It contains test-only title/artist/genre metadata. It contains no third-party music.
WAV inputs are generated in memory by `helpers.wav_bytes`; no encoder is
required to run the tests. The FFmpeg binary is not included in this repository.
