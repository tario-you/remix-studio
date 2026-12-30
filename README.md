# Remix studio

Drop in a song. Get a slowed, layered 氛围感 remix that starts on the best part, laid out like FL Studio so you can see and change every layer.

![The studio with a song loaded](docs/screenshot.png)

It runs on your own computer. Your songs are never uploaded anywhere.

## Run it

You need [Node](https://nodejs.org) 20 or newer, [uv](https://docs.astral.sh/uv/), ffmpeg and Rubber Band. On a Mac:

```bash
brew install node uv ffmpeg rubberband
```

```bash
git clone https://github.com/tario-you/remix-studio && cd remix-studio && npm start
```

Open http://localhost:4317 in Chrome and drop a song on the page. The first song downloads the stem and beat models, so it takes longer.

## What it does to a song

1. Splits it into vocals, piano, guitar, bass, drums and the rest.
2. Finds the tempo, the chords and the hook.
3. Slows it to 75% and lifts the voice a little, so it doesn't get that low, dragged sound.
4. Starts on the hook with the voice over a held synth, real strings and a bass that follow the song's own chords and dip on each beat, the way slowed Chinese DJ remixes do.

It starts clean on purpose. Guzheng, risers, a DJ kick, pad, supersaw, plucks, vocal chops, stutter, harmony, a beat and more are in the **Sounds** panel, each with a play button so you can hear it first.

Then you change what you want and press **Export MP4**. The video is the studio itself, playing.

## Controls

| Do this | To get this |
|---|---|
| Space | Play or pause |
| Drag BPM, Key or Voice up and down | Change speed, pitch, or how male or female the voice sounds, each on its own |
| **Sounds** | Press play to hear a sound on your song's chorus, then switch it on or slide it up to keep it |
| **Pick the feel** | Hear DJ style with or without the kick, voice + strings, or the song just slowed, and start from the one you like |
| Drag a clip, or its edge | Move it, or make it longer or shorter |
| Shift-drag a clip | Copy it |
| S | Split the selected clip at the playhead |
| Right-click | Delete a clip, note or step |
| Double-click an empty spot | Add a clip |
| Shift-drag on the ruler | Mark a loop |
| Cmd or Ctrl + scroll | Zoom |
| Cmd or Ctrl + Z | Undo |

## Remix with an AI agent

Each remix is one file, `songs/<id>/remix.json`: clips, notes, mixer and effects. Ask your agent to edit it ("drier vocals in the bridge", "more supersaw in the last hook"), then reload the page.

## Limits

- Tested on an Apple silicon Mac with Chrome. Linux should work; Windows is untested.
- Songs need a steady tempo in 4/4.
- Changing BPM, Key or Voice re-renders the stems, about 30 seconds on an M5 Pro.
- Use music you have the right to use. Sharing a remix of someone else's song may need their permission.

## Built with

[Demucs](https://github.com/adefossez/demucs) splits the stems, [Beat This!](https://github.com/CPJKU/beat_this) finds the beat, [Rubber Band](https://breakfastquay.com/rubberband/) changes tempo and pitch, [ffmpeg](https://ffmpeg.org) makes the MP4. The synths and effects are plain Web Audio.

MIT license.
