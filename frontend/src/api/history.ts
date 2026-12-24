import { createStore, delMany, set, values } from 'idb-keyval';
import type { ProcessRequest } from './types';

/**
 * Remembers where every image came from. The server keeps images in memory and
 * can lose them, so the browser must be able to have them made again. Steps are
 * also saved in the browser's own storage, so that the page can be reloaded.
 */
type Source = { file: File } | { sample: string } | { process: ProcessRequest };
export type Step = Source & { imageIds: string[]; time: number };

const DAY = 24 * 60 * 60 * 1000;
const steps = new Map<string, Step>();
const saved = createStore('image-workspace', 'steps');
const ignore = () => undefined;

const add = (step: Step) => step.imageIds.forEach((id) => steps.set(id, step));

const removeSaved = (gone: Step[]) =>
  delMany(gone.map((step) => step.imageIds[0]), saved).catch(ignore);

export function remember(imageIds: string[], source: Source) {
  const step = { ...source, imageIds, time: Date.now() };
  add(step);
  // Saving can fail in a private window. The images then last until a reload.
  void set(imageIds[0], step, saved).catch(ignore);
}

/** Bring back the steps from before a reload, and clear old leftovers. */
export async function recall() {
  const all = await values<Step>(saved).catch(() => []);
  const isOld = (step: Step) => step.time < Date.now() - DAY;
  void removeSaved(all.filter(isOld));
  all.filter((step) => !isOld(step)).forEach(add);
}

export const isKnown = (id: string) => steps.has(id);

/** Drop the steps of removed images that no other image depends on. */
export function forget(removed: string[], left: string[]) {
  const needed = new Set(historyOf(left));
  const gone = historyOf(removed).filter((step) => !needed.has(step));
  for (const step of gone) step.imageIds.forEach((id) => steps.delete(id));
  void removeSaved(gone);
}

/** The steps that lead to these images, oldest first. */
export function historyOf(imageIds: string[]): Step[] {
  const found = new Set<Step>();
  const visit = (id: string | null) => {
    const step = id && steps.get(id);
    if (!step || found.has(step)) return;
    if ('process' in step) {
      visit(step.process.image_id);
      visit(step.process.second_image_id);
    }
    found.add(step);
  };
  imageIds.forEach(visit);
  return [...found];
}

/** Adds steps to a request, in the form the server expects. */
export function addHistory(form: FormData, history: Step[]) {
  const described = history.map((step) => {
    if ('file' in step) {
      form.append('files', step.file);
      return { image_ids: step.imageIds };
    }
    if ('sample' in step) return { image_ids: step.imageIds, sample: step.sample };
    return { image_ids: step.imageIds, process: step.process };
  });
  form.append('history', JSON.stringify({ steps: described }));
}
