import { create } from 'zustand';

/** How far a longer task is. */
export interface Progress {
  /** From 0 to 1. */
  done: number;
  /** Shown in place of the percentage, for example while nobody can know it. */
  text?: string;
}

/** The tasks that go on while the person moves to another page. */
interface Tasks {
  upload: Progress | null;
  apply: Progress | null;
}

export const useProgress = create<Tasks>()(() => ({ upload: null, apply: null }));

export const percent = (done: number) => `${Math.floor(done * 100)}%`;

/** Show how far the upload of several files is, by their size. */
export function followUpload(files: File[]) {
  const total = files.reduce((sum, file) => sum + file.size, 0) || 1;
  const show = (upload: Progress | null) => useProgress.setState({ upload });
  let finished = 0;

  /** The part of this file that was sent, or null before there is something to send. */
  function sent(index: number, part: number | null) {
    const done = (finished + files[index].size * (part ?? 0)) / total;
    // The server still has to open the last image when all of it was sent.
    const isWaiting = part === null || (part === 1 && index === files.length - 1);
    const count = files.length > 1 ? `${index + 1} of ${files.length} · ` : '';
    show({ done, text: isWaiting ? 'Preparing…' : count + percent(done) });
  }

  if (files.length > 0) sent(0, 0);
  return {
    sent,
    next: (index: number) => {
      finished += files[index].size;
    },
    end: () => show(null),
  };
}

/** Milliseconds that a technique usually takes on this connection. */
let usual = 1200;

/**
 * Fill the button by how long techniques took before. The server cannot tell how far it is,
 * so there is no percentage, and the last part is only filled when the result is there.
 */
export function followTechnique() {
  const start = performance.now();
  const elapsed = () => performance.now() - start;
  const show = (done: number) => {
    const apply = { done, text: 'Applying…' };
    useProgress.setState({ apply });
    return apply;
  };
  const tick = () => show(Math.min(0.95, 1 - Math.exp((-1.6 * elapsed()) / usual)));
  tick();
  const timer = setInterval(tick, 40);
  return {
    end: (worked: boolean) => {
      clearInterval(timer);
      if (!worked) {
        useProgress.setState({ apply: null });
        return;
      }
      usual = Math.min(15_000, Math.max(300, (usual + elapsed()) / 2));
      const full = show(1);
      // Long enough to see it full, unless the next technique has already begun.
      setTimeout(() => {
        if (useProgress.getState().apply === full) useProgress.setState({ apply: null });
      }, 200);
    },
  };
}
