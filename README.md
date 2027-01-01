# tiktok-dj-mix

Reverse-engineer a sound. Give it a song or a TikTok or Douyin DJ mix and it takes it apart: every stem, every shout and effect, the songs and samples hidden inside, the words, and the notes. Each one gets a track of its own that you can hear alone, mute, or turn up and down while it plays.

![A DJ mix taken apart: its words on top, and a row for every track](docs/screenshot.png)

The picture shows a made-up mix, drawn for this page. Everything runs on your own computer. Your songs are never uploaded anywhere.

## What you get from a song

| | |
|---|---|
| **Tracks** | Voice, echo, drums, bass, piano, guitar, strings and synths. In a DJ mix also each shout, chop, riser, drum fill and melody the DJ put in, and one track with everything that is left, so nothing you hear is missing from the page |
| **Mute, Solo, volume** | On every track, while it plays. Your settings stay with the song; **Reset** puts them back |
| **Words** | Always on screen. What is sung or said right now lights up, with the song it comes from. Press a line to hear it from there |
| **Notes** | The switch at the top right shows twelve seconds up close: the notes of each melody, chord and bass line |
| **The original songs in it** | For a DJ mix: which songs it is made of, when each one plays, the exact piece the DJ took, and that song's own stems |
| **Search** | By title, singer, or any line of the lyrics |

Space plays and stops the song on the page. **Add a file** takes apart a song of your own: its stems and notes come by themselves. The words, the songs inside a mix and the separate shouts and effects come from the scripts under [Real vocals](#real-vocals).

## Run it

You need [Node](https://nodejs.org) 20 or newer, [uv](https://docs.astral.sh/uv/), ffmpeg and Rubber Band. On a Mac:

```bash
brew install node uv ffmpeg rubberband
```

```bash
git clone https://github.com/tario-you/tiktok-dj-mix && cd tiktok-dj-mix && npm start
```

Open http://localhost:4317 in Chrome and press **Add a file**. The first song downloads the stem and beat models, so it takes longer.

To start it from anywhere, put the `remix` command on your path once, from inside the folder:

```bash
ln -s "$PWD/remix" /usr/local/bin/remix
```

Then `remix` starts the studio if it is off and opens it, and `remix stop` turns it off. While it is on, it comes back by itself if it crashes.

## The playground

**Remix this song** opens the song in the playground: an FL Studio style screen where you build your own version, slowed, with new notes, beats and DJ clips. **‹ Songs** brings you back.

What it does to a song when you open it there:

1. Splits it into vocals, piano, guitar, bass, drums and the rest, and takes the echo out of the voice into its own layer.
2. Finds the tempo, the chords and the hook.
3. Plays it at 87.5%, like a record: slower and lower together, so nothing is re-made and the voice stays sharp.
4. Reads each part into notes: piano, guitar, strings, bass, and the notes sung.
5. Starts on the hook with the song's own music and no drums.

It starts clean on purpose. Held synth, strings, 808, guzheng, risers, a DJ kick, pad, supersaw, plucks, vocal chops, stutter, harmony, a beat and more are in the **Sounds** panel under **Sounds and effects**, each with a play button so you can hear it first.

Then you change what you want and press **Export MP4**. The video is the studio itself, playing.

### Controls

| Do this | To get this |
|---|---|
| Space | Play or pause |
| **‹ Songs** | Back to the songs and their tracks |
| Drag BPM, Key or Voice up and down | Change speed, pitch, or how male or female the voice sounds, each on its own |
| **Adjust**, or the sliders beside each track | One slider for speed and pitch, heard as you drag, plus reverb, echo and volume. **Pitch on its own** changes speed, pitch and tone apart, but softens the voice. Every effect starts off |
| **Sounds** | Press play to hear a sound on your song's chorus, then switch it on or slide it up to keep it |
| **Pick the feel** | Hear the real song slowed, the voice over one low note, or DJ style with or without the kick, and start from the one you like |
| Click a clip | Open its notes in the piano roll. Click to add a note, drag to move it, pull its end to stretch it |
| Edit a note in a part | That section switches from the recording to a recorded piano, guitar, strings or bass playing your notes. **Real instruments** switches all of them |
| Drag a sung note up or down | Change what the singer sings there. Right-click silences it |
| Scroll over the piano roll | Move around. With Cmd or Ctrl, zoom |
| **DJ clips** | Movie lines, spoken lines, anime voices and hooks. Play one, search the words in English or Chinese, then press Add or drag it onto the timeline |
| **Keyboards** | The soft leads, plucks and chords of Douyin DJ versions, plus the riffs played on them. Try a sound with the mouse or the computer keys (A to P, Z and X change octave), then press Add or drag it onto the timeline and edit its notes |
| **Stems** | Every stem of the open song on its own: play it, press its waveform to jump, and add it to the remix or take it out. A DJ mix lists the songs inside it first. Where the real voice was found, **Add** beside it puts it in the remix instead of the split one |
| **Lyrics** | What is sung in the open song, or in the one picked in the song list, line by line. Press a line to hear the song from there; the line being sung lights up. The search looks through the lyrics of every song, as written, in pinyin, or by characters that sound the same. |
| **TikTok beats** | The soft beats of DJ love songs: kick, clap, hats, bouncy bass, risers and a high voice chop. Play one over your song, press Add or drag it onto the timeline, then click its steps in the channel rack or its notes in the piano roll |
| **Pump**, with a beat on the timeline | How far the music dips under each kick |
| Drag a clip, or its edge | Move it, or make it longer or shorter |
| Shift-drag a clip | Copy it |
| S | Split the selected clip at the playhead |
| Right-click | Delete a clip, note or step |
| Double-click an empty spot | Add a clip |
| Shift-drag on the ruler | Mark a loop |
| Cmd or Ctrl + scroll | Zoom |
| Cmd or Ctrl + Z | Undo |

## Songs

The site opens on the library: every song with its cover, and beside the list the song you pick, taken apart. The studio finds and downloads every song on your lists by itself, so there is nothing to fetch. Press a cover to hear the song from its best part. The songs with the most stems come first, counting those of the songs inside a mix; a top ten keeps its own order. Under **The original songs in it**, where the exact piece that the DJ took is known, Play repeats just that piece, and **Whole song** plays all of it. When a DJ's edit is nowhere, you get another version.

The lists are yours to fill, in `songs/_library/lists.json`:

```json
[
  {
    "id": "hot",
    "name": "Hot on Douyin",
    "songs": [{ "key": "s1", "title": "晴天", "artist": "周杰伦", "rank": 1, "sec": 269 }]
  }
]
```

- `key` is any short name of letters and numbers, one per song.
- `sec` is the official length. It is optional, and helps the finder skip live versions and covers.
- `fill.py` works through the lists, and `find.py` looks on Kuwo and Bilibili first, then SoundCloud, NetEase and YouTube. Songs belong to the people who made them, so none come with this repo.
- `origin.py` names the song a DJ mix, remix or sped-up clip was made from: the first singer, the real title and its length. It asks Kugou, NetEase and Shazam what they hear, writes down what is sung with a small speech model on your computer and looks for those words in published lyrics, and says how many of these agree.

### Real vocals

A splitter guesses the voice out of a finished song, and out of a DJ mix it guesses badly. Where the real thing exists, these get it:

```bash
uv run stems.py --title "Run Away With Me" --artist "Carly Rae Jepsen" --sec 251 --out songs/real/run-away
uv run subtract.py --orig orig.webm --inst inst.m4a --out vocals.wav
```

- `stems.py` gets the original recording, its official instrumental and every other real stem, and keeps the best of each. `card.json` says where each came from and how it measured.
- `hear.py` writes down what is sung in each voice and when; `lyrics.py` then finds the published lyrics of what was heard and lays them over the song line by line, also where a DJ repeats, cuts or slows them. Lines no published lyric has stay as heard, in grey. A line that is not heard again when its place is listened to a second time (`songs/_library/again.json`) is left out, because a model makes words up where nobody sings clearly.
- `uv run words.py HEARD` writes the words of a whole DJ mix, line by line on the mix's own clock: each song's published lyric laid over what `hear.py` heard, hand corrections from `words.json`, and a printout of every second of singing left without a line. `align.py`, on a computer with an Nvidia card, finds when each line really starts; `--times` uses it.
- `uv run bits.py KEY` finds the exact pieces of each original that the DJ took for the mix KEY, by laying the mix's voice over the original's at every speed and pitch. A page that opens its song's original needs the DJ's tracks first (`tracks.py`). `uv run bits.py KEY --put`, then `uv run real.py KEY`, puts them on the page. After that, `uv run bits.py KEY --gaps` checks every stretch of the mix with no song marked: a song that plays on there without its singer gets those seconds too.
- `uv run bits.py --words=HEARD` then gives every piece the words its own song sings there. HEARD holds what each speech model heard in the original at each piece. A line of the published lyric is used only if it sounds like that; if none does, the piece shows what two models heard alike, and otherwise no words.
- `uv run little.py KEY SPEC.json SOUND.flac` cuts out the little bits a DJ lays over the songs of the mix KEY, such as shouts, vocal chops and risers. SPEC lists what each one is and every place it is heard; SOUND is the layer of the mix it is cut from. The page then shows a row for each: play it alone, or press a block to hear the mix there. Long ones, such as his beat and bass, lie at the bottom of the timeline. An open page shows new finds within 15 seconds, and takes new code by itself once nothing plays.
- `uv run sounds.py STEP DIR` finds the little bits that are not voices, in every mix at once: risers, crashes, whooshes, drum fills, stabs, and the DJ's own beat, bass line and tune. What comes back in the bars around is the beat; what does not is a little sound, and its shape names it. `pack` gathers the mixes in DIR, `split` and `band` run on a computer with an NVIDIA card, `find` works anywhere, and `put` puts the sounds on the page.
- `uv run tracks.py STEP DIR` makes one audio file for every track of a mix: each shout, effect, drum part, bass and tune, the singing, and the rest. They add up to the DJ's file, sample for sample, so muting one takes exactly that away. `split` and `fine` run on a computer with an NVIDIA card. `rows` gives the bass and music that no row covers one of their own: under a song whose own band plays on under the DJ, one for its bass and for each of its instruments, and for its drums once `whose` has found them to be the original's. `make` shares each layer out: rushing air to risers and crashes, what does not come back in the bars around to fills and stabs, and two tunes at once by the overtones of their notes; `check` adds them up and measures each track's places with and without it; `put` puts them on the page. Both scripts read the DJ file that plays, the one `songs/_library/src/KEY.json` names, and `put` refuses what was cut from another.
- `uv run beats.py STEP DIR` writes down the drums of every mix and proves that none is missing. `find` follows the kicks through the whole mix and starts a new section where the drums change their sound or tempo, break off or stop, each with its pattern in sixteenths; over soft or broken drums that is a first draft only. `check` holds the rows on the page against the sound, and names each place where drums play without a row, or where a beat row runs on after the music has stopped. Both take seconds, on any computer, from the layers `tracks.py split` leaves.
- `uv run tracknotes.py STEP DIR` writes down what is played in every track of a mix: the notes of each tune, chord part and bass line, the tune the singer sings, and every kick, snare, clap and hat. Two models listen ([Basic Pitch](https://github.com/spotify/basic-pitch) and [YourMT3](https://github.com/mimbres/YourMT3)), for basses and singers a pitch meter too, and a note stays only if the sound itself has it. `learn` sets how sure is sure enough on made-up mixes whose notes are known, which `madeup.py DIR` makes; `write` plays the notes back as plain tones and compares them with the track, beside the same notes moved by a few half tones or by a moment. `listen` needs an NVIDIA card.
- `python3 covers.py` finds the cover of every song in the library, and of every song inside a mix.
- For many songs, `gather.py --library DIR` only looks and downloads, which is light; `stems.py --judge` measures the folders it filled, on another computer if you like; `gather.py --settle DIR` puts what won in place.
- `subtract.py` lines the original up with its instrumental to a fraction of a sample and takes one from the other. What is left is the voice as it was recorded.
- Nothing is taken by its name. Many an "official instrumental" is the song with its voice cut out by a splitter; the card says so, and it is not used. A pair that leaves more than -15 dB where nobody sings is not called a stem.

## DJ clips

The voices in TikTok and Douyin DJ versions: a movie line (我养你啊), a soft spoken message, an anime voice, a hook from another song. No clips come with this repo, because the recordings belong to other people. You add your own, and they stay on your computer.

Put each clip in `songs/_clips/` as `<id>.flac`, and list it in `songs/_clips/songs.json`:

```json
[
  {
    "id": "are-you-lost",
    "text": "are you lost baby girl",
    "zh": "你迷路了吗，宝贝",
    "kind": "film",
    "from": "Actor, Film, Year",
    "url": "https://...",
    "sec": 1.8
  }
]
```

- `kind` is `film`, `spoken`, `anime`, `hook`, `shot`, `hype`, `mc` or `tag`. Each kind you have gets its own button on the page.
- `text`, `zh` and `from` are what the search looks through.
- `sec` is the clip's length in seconds.
- `hunt.json` and `packs.json` in the same folder are read too, if you want to keep separate lists.

New clips show up on an open page within 15 seconds.

## Keyboards

Each sound or riff goes on the timeline as notes, on a track of its own, moved to your song's key and speed. Up to eight keyboard tracks. Select one and press **Swap** on another sound to change what plays it.

The synth patches in `web/patches.js` come with this repo. Each one copies a sound measured inside a Douyin DJ version and links to the second it plays. The count on each row is how many of 58 Douyin DJ songs have a sound within 3.5 dB of it, comparing overtones every 20 ms. Recorded sounds and riffs from songs belong to other people, so you add your own and they stay on your computer: put the notes in `songs/_keys/` as `<file>.flac` and list everything in `songs/_keys/keys.json`:

```json
{
  "sounds": [
    {
      "id": "my-lead",
      "name": "My lead",
      "zh": "主音",
      "kind": "lead",
      "from": "Where it comes from",
      "url": "https://...",
      "how": "Sample",
      "amp": [0.002, 0, 1, 0.05],
      "zones": [["my-lead-60", 60, 0, 0.12, 0.38]]
    }
  ],
  "riffs": [
    {
      "id": "my-riff",
      "name": "Song name",
      "from": "Artist at 1:30",
      "url": "https://...",
      "kind": "drop",
      "sound": "my-lead",
      "bpm": 128,
      "home": 0,
      "bars": 4,
      "notes": [[0, 0.125, 72, 0.8]]
    }
  ]
}
```

- A sound's `kind` is `lead`, `pluck`, `chord`, `piano`, `organ`, `stab`, `bell`, `pad` or `bass`. A riff's is `drop`, `intro` or `fill`.
- `zones` are the recorded notes: file, MIDI note, cents off, and where a held note loops, in seconds. Leave the loop out for a sound that dies away.
- `amp` is attack, decay, sustain and release.
- A sound can also be a synth patch: `osc` and `filter` as in `web/patches.js`, instead of `zones`.
- `home` is the riff's major key, 0 for C up to 11 for B. For a minor key, use the major key with the same notes.
- `notes` are start and length in bars, MIDI note and loudness from 0 to 1.

## TikTok beats

Five beats and seventeen single sounds, all drawn in Web Audio by `web/beats.js`, so nothing is sampled. They follow 58 Douyin DJ versions of love songs, measured one by one:

- 48 of the 58 have a kick on every beat, and 42 of those a clap on 2 and 4.
- The kick slides from about 195 Hz down to 46 Hz and stops at half a beat. The music dips about 11 dB under it, then jumps back.
- Of the 48: a bouncing bass in 26, a bass on every half beat in 9, a bass only between kicks in 4, and no fixed bass rhythm in 9.

The shaker, snares, snap and voice chop are made by ear, not measured. The bass follows your song's chords, and the song's own bass goes quiet while it plays.

To use your own recording in place of a built sound, put it in `songs/_beats/` as `<id>.flac` and list it in `songs/_beats/beats.json`:

```json
{
  "sounds": [
    { "id": "my-kick", "for": "tk-kick", "name": "My kick", "row": "Kick", "kind": "kick", "why": "Where it comes from", "steps": [0, 4, 8, 12] }
  ]
}
```

- `for` is the built sound it replaces in every beat you add: `tk-kick`, `tk-clap`, `tk-open` or any other name in `web/beats.js`.
- `steps` is what Add puts on the timeline, out of 16 steps for 4 kicks.

## Remix with an AI agent

Each remix is one file, `songs/<id>/remix.json`: clips, notes, mixer and effects. Ask your agent to edit it ("drier vocals in the bridge", "more supersaw in the last hook"), then reload the page.

## Limits

- Tested on an Apple silicon Mac with Chrome. Linux should work; Windows is untested.
- Songs need a steady tempo in 4/4.
- The notes are read by a model, so some are missing or wrong. Until you edit a part you hear the recording.
- With **Pitch on its own**, a new speed, pitch or tone takes a few seconds to render. The pitches either side are then made ahead, so the next click is instant.
- Use music and clips you have the right to use. Sharing a remix of someone else's song may need their permission.

## Built with

[Demucs](https://github.com/adefossez/demucs) splits the stems, [audio-separator](https://github.com/nomadkaraoke/python-audio-separator) with a dereverb model by anvuew dries the voice, [Beat This!](https://github.com/CPJKU/beat_this) finds the beat, [Rubber Band](https://breakfastquay.com/rubberband/) changes tempo and pitch, [ffmpeg](https://ffmpeg.org) makes the MP4. The synths and effects are plain Web Audio.

MIT license.
