// Synth patches for the Keyboards page, played by voice() in keys.js. No recordings here, only numbers.
// Each copies the sound named in `from`: a search moved the numbers until a rendered note measured like the original,
// and of all the sounds in the library its own original came out nearest.
export const PATCHES = [
  // measured 4.9 dB from the original, averaged over 40 bands
  {
    id: 'didi',
    name: 'MCYY beep',
    zh: 'mcyy滴滴滴',
    kind: 'lead',
    from: '单走一个六 DJ sound set',
    url: 'https://www.bilibili.com/video/BV171421X7dP?t=166',
    how: 'Rebuilt',
    order: 6,
    mid: 60,
    gain: 1.61,
    amp: [0.0316, 0.229, 0.0408, 0.05],
    osc: [
      {
        w: [
          0.928, 0.131, 0.348, 0.253, 0.164, 0.183, 0.191, 0.163, 0.103, 0.16, 0.0855, 0.113, 0.0901, 0.0501, 0.0726, 0.0252,
          0.0952, 0.0209, 0.0107, 0.0722, 0.0198, 0.0139, 0.00889, 0.0705,
        ],
        n: 1,
        mix: 0.295,
      },
    ],
    filter: [9650, 7.41, 0.833, 0.0992, 1],
  },
  // measured 5.4 dB from the original, averaged over 40 bands
  {
    id: 'epiano',
    name: 'E.piano 01',
    zh: '电钢琴',
    kind: 'piano',
    from: 'FL Studio Mobile, M32DCCLXVII demo',
    url: 'https://www.bilibili.com/video/BV1BR4y1u7N6?t=54',
    how: 'Rebuilt',
    order: 254,
    mid: 65,
    gain: 0.045,
    amp: [0.0152, 0.407, 0.34, 0.05],
    osc: [
      {
        w: [
          0.377, 0.177, 0.00545, 0.0673, 0.0438, 0.0003, 0.000741, 0.00153, 0.000473, 0.00238, 0.000354, 0.000355, 0.000676,
          0.0016, 0.000539, 0.00102, 0.000581, 0.000349, 0.00045, 0.000589, 0.0003, 0.000765, 0.00133, 0.0003,
        ],
        n: 3,
        det: 0.619,
        mix: 1.75,
      },
    ],
    filter: [600, 1.95, 2.89, 0.01, 0],
  },
  // measured 1.4 dB from the original, averaged over 40 bands
  {
    id: 'untitled',
    name: 'Soft lead',
    zh: '未命名',
    kind: 'lead',
    from: '单走一个六 DJ sound set',
    url: 'https://www.bilibili.com/video/BV171421X7dP?t=126',
    how: 'Rebuilt',
    order: 3,
    mid: 54,
    gain: 6.82,
    amp: [0.0165, 0.384, 0, 0.05],
    osc: [
      {
        w: [
          0.614, 0.721, 0.185, 0.0642, 0.115, 0.0528, 0.053, 0.0329, 0.0479, 0.00524, 0.0289, 0.00371, 0.0157, 0.00603, 0.00269,
          0.00625, 0.011, 0.00181, 0.00336, 0.00414, 0.00203, 0.000696, 0.000384, 0.00062,
        ],
        n: 3,
        det: 4.45,
        mix: 0.03,
      },
    ],
    filter: [2670, 8.23, 2, 0.01, 0.0985],
  },
  // measured 4.9 dB from the original, averaged over 40 bands
  {
    id: 'xuanlv',
    name: 'Melody lead',
    zh: '旋律',
    kind: 'lead',
    from: '单走一个六 DJ sound set',
    url: 'https://www.bilibili.com/video/BV171421X7dP?t=163',
    how: 'Rebuilt',
    order: 5,
    mid: 68,
    gain: 0.715,
    amp: [0.0239, 0.453, 0.00218, 0.05],
    osc: [
      {
        w: [
          0.53, 0.0343, 0.192, 0.026, 0.116, 0.0186, 0.0565, 0.0104, 0.0383, 0.00628, 0.0272, 0.00244, 0.0173, 0.00293, 0.0135,
          0.00441, 0.00952, 0.00484, 0.0197, 0.0028, 0.00261, 0.00559, 0.00415, 0.00364,
        ],
        n: 1,
        mix: 0.315,
      },
    ],
    filter: [6120, 4.99, 0.00072, 0.0786, 0.221],
  },
  // measured 4.9 dB from the original, averaged over 40 bands
  {
    id: 'whistle',
    name: 'Whistle',
    zh: '口哨',
    kind: 'lead',
    from: '单走一个六 DJ sound set',
    url: 'https://www.bilibili.com/video/BV171421X7dP?t=194',
    how: 'Rebuilt',
    order: 10,
    mid: 80,
    gain: 0.235,
    amp: [0.0237, 0.441, 0, 0.05],
    osc: [
      {
        w: [
          0.639, 0.0153, 0.146, 0.0134, 0.0571, 0.00819, 0.0322, 0.00372, 0.0203, 0.00357, 0.00971, 0.000535, 0.00398, 0.00109,
          0.00198, 0.000643, 0.00129, 0.00245, 0.00115, 0.0003, 0.00161, 0.000574,
        ],
        n: 1,
        mix: 0.828,
      },
    ],
    filter: [3820, 10.3, 0, 0.0145, 0.969],
  },
  // measured 4.1 dB from the original, averaged over 40 bands
  {
    id: 'tuhai',
    name: 'Tuhai lead',
    zh: '土嗨',
    kind: 'lead',
    from: 'Serum, 吃瓜王萌零 lesson',
    url: 'https://www.bilibili.com/video/BV18g1oYaEth?t=23',
    how: 'Rebuilt',
    order: 38,
    mid: 72,
    gain: 0.092,
    amp: [0.0234, 3.57, 0.461, 0.05],
    osc: [
      { w: 'sawtooth', n: 5, det: 47.2, mix: 2 },
      { w: 'square', semi: 12, n: 1, mix: 0.503 },
    ],
    filter: [8820, 3.72, 0.342, 0.144, 0.133],
    drive: 5.7,
    vib: [10.6, 30, 0.2],
    glide: 0.05,
  },
  // measured 4.3 dB from the original, averaged over 40 bands
  {
    id: 'egoism',
    name: 'Lead Egoism',
    kind: 'lead',
    from: 'Vandalism pack, 零字节 lesson',
    url: 'https://www.bilibili.com/video/BV1iDQpYZEch?t=202',
    how: 'Rebuilt',
    order: 28,
    mid: 75,
    gain: 0.245,
    amp: [0.0386, 3.73, 0, 0.05],
    osc: [
      {
        w: [
          0.367, 0.00175, 0.23, 0.00134, 0.126, 0.00154, 0.0836, 0.00113, 0.0531, 0.00136, 0.0246, 0.000515, 0.0236, 0.000913,
          0.0293, 0.0007, 0.0223, 0.00058, 0.0191, 0.00227, 0.0372, 0.00171, 0.0134, 0.000342,
        ],
        n: 3,
        det: 26.3,
        mix: 0.593,
      },
    ],
    filter: [8910, 7.35, 4.04, 0.2, 0.337],
  },
];
