# Original sample episode

For application setup, see the [main README](../README.md). Rendered videos are generated locally and are not included in this repository.

`the-lantern-at-worlds-end.txt` is an original short fantasy story included for demonstration. The two illustrations in `illustrations/` were generated for this project using Codex's built-in image generation tool; the dragon image used the bridge image as a visual reference. They are pre-created example assets, not evidence that an image-generation provider is configured in the application.

`render_sample.py` creates a temporary library, imports the story and illustrations, synthesizes a simple original sine-wave score and bell, and renders the episode using the regular job worker. It then compresses the video for distribution, keeping the encoded audio. It uses the offline rule-based Director, system speech and FFmpeg. It does not call paid APIs or change the normal library. From the project directory, with the Python environment, FFmpeg, FFprobe, and a local speech engine configured:

```sh
python sample/render_sample.py
```

The script writes `sample-cinematic-art.mp4`; use `--output PATH` for another destination. It refuses to overwrite a file unless `--force` is specified. The rendered sample is a local demonstration, not a verification of Docker, live ComfyUI, paid providers, or the full production suite.
