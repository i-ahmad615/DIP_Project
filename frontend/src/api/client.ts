import { fitUpload } from './fitUpload';
import { addHistory, historyOf, remember } from './history';
import type {
  Histogram,
  ImageInfo,
  Operation,
  ProcessRequest,
  ProcessResponse,
  Sample,
  SaveFormat,
} from './types';

/** The server could not be reached at all, as opposed to refusing a request. */
export class OfflineError extends Error {
  constructor() {
    super('The server is not responding. Try again in a moment.');
  }
}

/** The server no longer has an image that the request is about. */
class LostImageError extends Error {}

async function send(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new OfflineError();
  }
  if (response.ok) return response;
  // The development proxy answers with an empty 5xx when the server is down.
  const body = await response.json().catch(() => null);
  if (response.status === 410) throw new LostImageError(body?.detail);
  if (typeof body?.detail === 'string') throw new Error(body.detail);
  if (response.status >= 502) throw new OfflineError();
  if (response.status === 500 && body === null) throw new OfflineError();
  throw new Error('The server could not complete this request.');
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  return (await send(path, init)).json() as Promise<T>;
}

/** The most bytes of files that one request may carry, or null for no limit. */
let requestLimit: number | null = null;

export async function loadLimit() {
  const limits = await json<{ request_files: number | null }>('/api/limits');
  requestLimit = limits.request_files;
  return requestLimit;
}

/** Send a request about images. If the server lost them, have them made again. */
async function sendAbout(
  imageIds: string[],
  path: string,
  fields: Record<string, string> | null = null,
): Promise<Response> {
  const form = new FormData();
  for (const [name, value] of Object.entries(fields ?? {})) form.append(name, value);
  try {
    return await send(path, fields ? { method: 'POST', body: form } : undefined);
  } catch (error) {
    if (!(error instanceof LostImageError)) throw error;
  }

  let history = historyOf(imageIds);
  const uploads = history.filter((step) => 'file' in step);
  const size = uploads.reduce((sum, step) => sum + step.file.size, 0);
  if (requestLimit !== null && size > requestLimit) {
    // Too much for one request, so the files go first, one at a time.
    for (const step of uploads) {
      const part = new FormData();
      addHistory(part, [step]);
      await send('/api/restore', { method: 'POST', body: part });
    }
    history = history.filter((step) => !('file' in step));
  }
  addHistory(form, history);
  return send(path, { method: 'POST', body: form });
}

export const listOperations = () => json<Operation[]>('/api/operations');
export const listSamples = () => json<Sample[]>('/api/samples');

/** Which of these images the server still has. */
export const findAvailable = async (imageIds: string[]): Promise<string[]> =>
  imageIds.length === 0 ? [] : json('/api/images/available', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(imageIds),
  });

/** Upload a file, or a smaller copy of it when the server cannot take it whole. */
export async function uploadImage(original: File) {
  const reduced = requestLimit !== null && original.size > requestLimit;
  // Copied into memory, because a phone may take back access to the file.
  const file = reduced
    ? await fitUpload(original, requestLimit!)
    : new File([await original.arrayBuffer()], original.name, { type: original.type });
  const body = new FormData();
  body.append('file', file);
  const image = await json<ImageInfo>('/api/images', { method: 'POST', body });
  remember([image.id], { file });
  return { image, reduced };
}

export async function openSample(sample: string) {
  const image = await json<ImageInfo>(`/api/samples/${sample}`, { method: 'POST' });
  remember([image.id], { sample });
  return image;
}

export const deleteImage = (id: string) => send(`/api/images/${id}`, { method: 'DELETE' });

export async function processImage(request: ProcessRequest) {
  const inputs = [request.image_id, request.second_image_id].filter((id) => id !== null);
  const response = await sendAbout(inputs, '/api/process', { request: JSON.stringify(request) });
  const result = (await response.json()) as ProcessResponse;
  remember(result.outputs.map((output) => output.image.id), { process: request });
  return result;
}

export const sampleUrl = (id: string) => `/api/samples/${id}/view`;

/** Address of an image for display. Without a size it has all of its pixels. */
export const viewUrl = (id: string, size?: number) =>
  `/api/images/${id}/view${size ? `?size=${size}` : ''}`;

const restoredViews = new Map<string, Promise<string>>();

/** Address of a view the server had lost. It then lives in the browser instead. */
export function restoreView(id: string, size?: number): Promise<string> {
  const address = viewUrl(id, size);
  let request = restoredViews.get(address);
  if (!request) {
    request = sendAbout([id], address)
      .then((response) => response.blob())
      .then((blob) => URL.createObjectURL(blob));
    request.catch(() => restoredViews.delete(address));
    restoredViews.set(address, request);
  }
  return request;
}

const histograms = new Map<string, Promise<Histogram>>();

export function getHistogram(id: string): Promise<Histogram> {
  let request = histograms.get(id);
  if (!request) {
    request = sendAbout([id], `/api/images/${id}/histogram`).then((response) => response.json());
    request.catch(() => histograms.delete(id));
    histograms.set(id, request);
  }
  return request;
}

/** Download an image. Fetched first, so that an error can be shown properly. */
export async function saveImage(id: string, format: SaveFormat, quality: number) {
  const response = await sendAbout(
    [id],
    `/api/images/${id}/download?format=${format}&quality=${quality}`,
  );
  const header = response.headers.get('Content-Disposition') ?? '';
  const encoded = header.split("filename*=UTF-8''")[1];
  const filename = encoded ? decodeURIComponent(encoded) : `image.${format}`;

  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
  return filename;
}
