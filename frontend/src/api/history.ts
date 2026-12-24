import type { ProcessRequest } from './types';

/**
 * Remembers where every image came from. The server keeps images in memory and
 * can lose them, so the browser must be able to have them made again.
 */
type Source = { file: File } | { sample: string } | { process: ProcessRequest };
export type Step = Source & { imageIds: string[] };

const steps = new Map<string, Step>();

export function remember(imageIds: string[], source: Source) {
  const step = { ...source, imageIds };
  for (const id of imageIds) steps.set(id, step);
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
