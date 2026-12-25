import { newPuzzle } from './api/client';

/** Shows the server that this browser took its time. It counts for one request. */
export interface Proof {
  puzzle: string;
  answers: number[];
}

/** Takes about a second, more on an old phone. */
export async function proveHuman(): Promise<Proof> {
  const puzzle = await newPuzzle();
  const worker = new Worker(new URL('./robotWorker.ts', import.meta.url), { type: 'module' });
  try {
    const answers = await new Promise<number[]>((resolve, reject) => {
      worker.onmessage = ({ data }: MessageEvent<number[]>) => resolve(data);
      worker.onerror = () => reject(new Error('This browser could not finish the check.'));
      worker.postMessage(puzzle);
    });
    return { puzzle: puzzle.puzzle, answers };
  } finally {
    worker.terminate();
  }
}
