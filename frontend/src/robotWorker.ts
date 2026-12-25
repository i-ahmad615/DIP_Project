/**
 * Solves the puzzles of the check "I'm not a robot", without slowing down the page.
 *
 * For every puzzle, it looks for a number so that the SHA-256 hash of the puzzle and the
 * number starts with some zero bits. The browser has its own SHA-256, but it answers
 * later, which would be much too slow for so many tries.
 */

const K = new Uint32Array(64);
const START = new Uint32Array(8);

/** The first 32 bits of the part behind the point. */
const fraction = (value: number) => ((value - Math.floor(value)) * 2 ** 32) >>> 0;

for (let candidate = 2, found = 0; found < 64; candidate++) {
  let isPrime = true;
  for (let i = 2; i * i <= candidate; i++) if (candidate % i === 0) isPrime = false;
  if (!isPrime) continue;
  if (found < 8) START[found] = fraction(Math.sqrt(candidate));
  K[found++] = fraction(Math.cbrt(candidate));
}

const w = new Uint32Array(64);

/** Mixes the next 64 bytes of a text into the state. */
function mix(state: Uint32Array, bytes: Uint8Array, offset: number) {
  for (let i = 0; i < 16; i++) {
    const at = offset + 4 * i;
    w[i] = (bytes[at] << 24) | (bytes[at + 1] << 16) | (bytes[at + 2] << 8) | bytes[at + 3];
  }
  for (let i = 16; i < 64; i++) {
    const x = w[i - 15];
    const y = w[i - 2];
    const s0 = ((x >>> 7) | (x << 25)) ^ ((x >>> 18) | (x << 14)) ^ (x >>> 3);
    const s1 = ((y >>> 17) | (y << 15)) ^ ((y >>> 19) | (y << 13)) ^ (y >>> 10);
    w[i] = w[i - 16] + s0 + w[i - 7] + s1;
  }
  let [a, b, c, d, e, f, g, h] = state;
  for (let i = 0; i < 64; i++) {
    const s1 = ((e >>> 6) | (e << 26)) ^ ((e >>> 11) | (e << 21)) ^ ((e >>> 25) | (e << 7));
    const t1 = (h + s1 + ((e & f) ^ (~e & g)) + K[i] + w[i]) | 0;
    const s0 = ((a >>> 2) | (a << 30)) ^ ((a >>> 13) | (a << 19)) ^ ((a >>> 22) | (a << 10));
    const t2 = (s0 + ((a & b) ^ (a & c) ^ (b & c))) | 0;
    h = g;
    g = f;
    f = e;
    e = (d + t1) | 0;
    d = c;
    c = b;
    b = a;
    a = (t1 + t2) | 0;
  }
  state[0] += a;
  state[1] += b;
  state[2] += c;
  state[3] += d;
  state[4] += e;
  state[5] += f;
  state[6] += g;
  state[7] += h;
}

function solve(text: string, bits: number): number {
  const start = new TextEncoder().encode(text);
  const state = new Uint32Array(8);
  // Whole blocks at the start are the same for every try.
  const whole = Math.floor(start.length / 64) * 64;
  const common = START.slice();
  for (let offset = 0; offset < whole; offset += 64) mix(common, start, offset);
  const rest = start.subarray(whole);

  const bytes = new Uint8Array(128);
  for (let answer = 0; ; answer++) {
    const digits = String(answer);
    const length = rest.length + digits.length;
    const size = length + 9 > 64 ? 128 : 64;
    bytes.fill(0);
    bytes.set(rest);
    for (let i = 0; i < digits.length; i++) bytes[rest.length + i] = digits.charCodeAt(i);
    bytes[length] = 0x80;
    const total = (whole + length) * 8;
    bytes[size - 2] = total >>> 8;
    bytes[size - 1] = total & 255;

    state.set(common);
    for (let offset = 0; offset < size; offset += 64) mix(state, bytes, offset);
    if (state[0] >>> (32 - bits) === 0) return answer;
  }
}

self.onmessage = ({ data }: MessageEvent<{ puzzle: string; count: number; bits: number }>) => {
  const { puzzle, count, bits } = data;
  const answers: number[] = [];
  while (answers.length < count) {
    answers.push(solve(`${puzzle}.${answers.length}.`, bits));
    // The page shows how many there are already.
    self.postMessage(answers);
  }
};
