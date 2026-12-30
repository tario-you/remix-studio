// Every sound in the panel: what it is called, what it does, how to hear it, and what its switch or slider changes.
// hear: [label, (project, x) => ...] turns the bare voice + low note chorus into an example, stronger than you would mix it.
import { stutter, putFx } from './remix.js';
const set = (o) => (p) => Object.assign(p.master, o);
const layer = (tr, vol) => (p, x) => x.put(tr, vol);

// what 120 popular Chinese DJ songs have in common, then the free recordings that match
export const DJ = [
  {
    name: 'Held synth',
    why: 'Organ-like chords that never die off.',
    track: 'hold',
    hear: [['Play', (p, x) => (x.mute('line'), x.put('hold', -3))]],
  },
  {
    name: 'Dip on each beat',
    why: 'The held sounds duck and jump back. In 112 of 120 songs.',
    amount: { id: 'pump', max: 1 },
    hear: [['Play', (p, x) => (x.put('hold', -3), x.put('sub', -5), (p.pump = 1))]],
  },
  {
    name: 'DJ kick',
    why: 'A kick on every beat. In 106 of 120 songs.',
    beat: true,
    hear: [['Play', (p, x) => (x.put('hold', -5), x.beat(), (p.pump = 0.8))]],
  },
  {
    name: 'Strings',
    why: 'Real violins and cellos, held.',
    track: 'strings',
    hear: [['Play', (p, x) => (x.mute('line'), x.put('strings', -4))]],
  },
  { name: 'Guzheng', why: 'Plucked Chinese-style zither.', track: 'zither', hear: [['Play', layer('zither', -1)]] },
  {
    name: 'Guzheng sweep',
    why: 'A run up the strings into the next part.',
    fx: 'sweep',
    hear: [['Play', (p, x) => x.fx('sweep')]],
    lead: 0.62,
  },
  {
    name: 'Riser',
    why: 'Rushing air that builds up to the drop.',
    fx: 'rise',
    hear: [['Play', (p, x) => x.fx('rise')]],
    lead: 1.02,
  },
  { name: 'Fall', why: 'Air dropping away after the drop.', fx: 'fall', hear: [['Play', (p, x) => x.fx('fall')]] },
  {
    name: 'Reverse whoosh',
    why: 'A quick suck in before the next part.',
    fx: 'whoosh',
    hear: [['Play', (p, x) => x.fx('whoosh')]],
    lead: 0.6,
  },
  { name: 'Deep hit', why: 'One low boom right on the drop.', fx: 'impact', hear: [['Play', (p, x) => x.fx('impact')]] },
];
export const SOUNDS = [
  { name: 'Low note', why: 'One soft low note at a time, held under the words.', track: 'line', hear: [['Play', () => {}]] },
  { name: 'Pad', why: 'Soft, blurry chords behind everything.', track: 'pad', hear: [['Play', layer('pad', 1)]] },
  { name: 'Supersaw', why: 'Huge, wide, emotional wall of synth.', track: 'saw', hear: [['Play', layer('saw', 5)]] },
  { name: 'Pluck / arp', why: 'Short notes running around, sparkly.', track: 'pluck', hear: [['Play', layer('pluck', 3)]] },
  { name: '808', why: 'Deep bass you feel. Use headphones.', track: 'sub', hear: [['Play', layer('sub', 0)]] },
  {
    name: 'Vocal chops',
    why: 'The voice cut up and played like a keyboard.',
    track: 'chops',
    hear: [['Play', (p, x) => (x.put('chops', 2), x.mute('vocals'))]],
  },
  {
    name: 'Riser + drop',
    why: 'Tension builds, then everything hits.',
    fx: 'riser',
    hear: [['Play', (p, x) => (x.riser(), x.put('saw', 3), x.put('sub', -2))]],
    lead: 1,
  },
  {
    name: 'Sidechain',
    why: 'The proper name for "dip on each beat", up above.',
    amount: { id: 'pump', max: 1 },
    hear: [['Play', (p, x) => ((p.pump = 1), x.put('pad', 2), x.put('saw', 3))]],
  },
  {
    name: 'Reverb',
    why: 'Wet is far away and dreamy. Dry is close and clear.',
    amount: { at: 'master', id: 'room', max: 1.1 },
    hear: [
      ['Dry', set({ room: 0 })],
      ['Wet', (p) => ((p.master.room = 1.1), (p.tracks.vocals.rev = 0.8), (p.tracks.line.rev = 0.6))],
    ],
  },
  {
    name: 'Delay',
    why: 'Words echo and fade.',
    amount: { at: 'master', id: 'echo', max: 2 },
    hear: [['Play', (p) => ((p.master.echo = 1.7), (p.tracks.vocals.dly = 0.5))]],
  },
  {
    name: 'Low-pass',
    why: 'Muffled, underwater.',
    amount: { at: 'master', id: 'warm', max: 1 },
    hear: [['Play', set({ warm: 1 })]],
  },
  {
    name: 'High-pass',
    why: 'Thin, like a phone speaker.',
    amount: { at: 'master', id: 'thin', max: 1 },
    hear: [['Play', set({ thin: 1, vol: 1 })]],
  },
  {
    name: 'Formant',
    why: 'More female or more male, same notes.',
    amount: { id: 'voice', min: -5, max: 7, step: 0.5, late: true },
    hear: [
      ['More male', (p, x) => x.take(-4)],
      ['More female', (p, x) => x.take(3)],
    ],
  },
  {
    name: 'Saturation',
    why: 'Warmer, thicker, a bit gritty.',
    amount: { at: 'master', id: 'grit', max: 1 },
    hear: [['Play', set({ grit: 1 })]],
  },
  {
    name: 'Bitcrush',
    why: 'Crunchy, like an old game.',
    amount: { at: 'master', id: 'crush', max: 1 },
    hear: [['Play', set({ crush: 0.75 })]],
  },
  {
    name: 'Stutter',
    why: 'A word repeats fast, li-li-like this.',
    stutter: true,
    hear: [['Play', (p, x) => stutter(p, x.song, x.voice, x.a + 0.1, x.b - 0.1)]],
  },
  {
    name: 'Harmony',
    why: 'Another voice singing along on higher notes.',
    track: 'harmony',
    hear: [['Play', layer('harmony', -3)]],
  },
];
export const MORE = [
  {
    name: "The song's piano",
    why: 'From the real song. Each note fades. 111 of 120 DJ songs barely use one.',
    track: 'piano',
    hear: [['Play', (p, x) => (x.mute('line'), x.show('piano', 0))]],
  },
  { name: 'Bells', why: 'Clean music-box notes.', track: 'bells', hear: [['Play', layer('bells', -2)]] },
  { name: 'Beat', why: 'New kick, snare and hats.', track: 'kit', hear: [['Play', layer('kit', -3)]] },
  { name: 'Original drums', why: 'The drums from the real song.', track: 'drums', hear: [['Play', layer('drums', 0)]] },
  {
    name: 'Reverse',
    why: 'The next word played backwards into itself.',
    track: 'ghost',
    hear: [['Play', layer('ghost', 0)]],
    lead: 1,
  },
  {
    name: 'Tape wobble',
    why: 'Pitch drifts, like an old cassette.',
    amount: { at: 'master', id: 'wobble', max: 1 },
    hear: [['Play', set({ wobble: 1 })]],
  },
  { name: 'Vinyl crackle', why: 'Dusty record noise.', track: 'vinyl', hear: [['Play', layer('vinyl', 20)]] },
];
