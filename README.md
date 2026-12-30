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

1. Splits it into vocals, piano, guitar, bass, drums and the rest, and takes the echo out of the voice into its own layer.
2. Finds the tempo, the chords and the hook.
3. Plays it at 87.5%, like a record: slower and lower together, so nothing is re-made and the voice stays sharp.
4. Reads each part into notes: piano, guitar, strings, bass, and the notes sung.
5. Starts on the hook with the song's own music and no drums.

It starts clean on purpose. Held synth, strings, 808, guzheng, risers, a DJ kick, pad, supersaw, plucks, vocal chops, stutter, harmony, a beat and more are in the **Sounds** panel, each with a play button so you can hear it first.

Then you change what you want and press **Export MP4**. The video is the studio itself, playing.

## Controls

| Do this | To get this |
|---|---|
| Space | Play or pause |
| Drag BPM, Key or Voice up and down | Change speed, pitch, or how male or female the voice sounds, each on its own |
| **Adjust**, or the sliders beside each track | One slider for speed and pitch, heard as you drag, plus reverb, echo and volume. **Pitch on its own** changes speed, pitch and tone apart, but softens the voice. Every effect starts off |
| **Sounds** | Press play to hear a sound on your song's chorus, then switch it on or slide it up to keep it |
| **Pick the feel** | Hear the real song slowed, the voice over one low note, or DJ style with or without the kick, and start from the one you like |
| Click a clip | Open its notes in the piano roll. Click to add a note, drag to move it, pull its end to stretch it |
| Edit a note in a part | That section switches from the recording to a recorded piano, guitar, strings or bass playing your notes. **Real instruments** switches all of them |
| Drag a sung note up or down | Change what the singer sings there. Right-click silences it |
| Scroll over the piano roll | Move around. With Cmd or Ctrl, zoom |
| **DJ clips** | Your own folder of shouts and hooks. Play one, search the words, then press Add or drag it onto the timeline |
| Drag a clip, or its edge | Move it, or make it longer or shorter |
| Shift-drag a clip | Copy it |
| S | Split the selected clip at the playhead |
| Right-click | Delete a clip, note or step |
| Double-click an empty spot | Add a clip |
| Shift-drag on the ruler | Mark a loop |
| Cmd or Ctrl + scroll | Zoom |
| Cmd or Ctrl + Z | Undo |

## DJ clips

The page reads `songs/_clips/`, which stays on your computer. Put each clip there as `<id>.flac` and list it in `songs/_clips/hunt.json`:

```json
[{ "id": "hands-up", "text": "Put your hands up", "zh": "举起双手", "kind": "hype", "from": "Artist, Song, Year", "sec": 1.8 }]
```

`kind` is `hype`, `hook`, `mc`, `tag` or `shot`.

## Remix with an AI agent

Each remix is one file, `songs/<id>/remix.json`: clips, notes, mixer and effects. Ask your agent to edit it ("drier vocals in the bridge", "more supersaw in the last hook"), then reload the page.

## Limits

- Tested on an Apple silicon Mac with Chrome. Linux should work; Windows is untested.
- Songs need a steady tempo in 4/4.
- The notes are read by a model, so some are missing or wrong. Until you edit a part you hear the recording.
- With **Pitch on its own**, a new speed, pitch or tone takes a few seconds to render. The pitches either side are then made ahead, so the next click is instant.
- Use music you have the right to use. Sharing a remix of someone else's song may need their permission.

## Built with

[Demucs](https://github.com/adefossez/demucs) splits the stems, [audio-separator](https://github.com/nomadkaraoke/python-audio-separator) with a dereverb model by anvuew dries the voice, [Beat This!](https://github.com/CPJKU/beat_this) finds the beat, [Rubber Band](https://breakfastquay.com/rubberband/) changes tempo and pitch, [ffmpeg](https://ffmpeg.org) makes the MP4. The synths and effects are plain Web Audio.

MIT license.
