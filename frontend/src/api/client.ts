import type {
  Histogram,
  Operation,
  Params,
  ProcessResponse,
  Sample,
  SaveFormat,
  UploadResponse,
} from './types';

/** The server could not be reached at all, as opposed to refusing a request. */
export class OfflineError extends Error {
  constructor() {
    super('The Python server is not responding. Check that it is still running.');
  }
}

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
  if (typeof body?.detail === 'string') throw new Error(body.detail);
  if (response.status >= 502) throw new OfflineError();
  if (response.status === 500 && body === null) throw new OfflineError();
  throw new Error('The server could not complete this request.');
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  return (await send(path, init)).json() as Promise<T>;
}

export const listOperations = () => json<Operation[]>('/api/operations');
export const listSamples = () => json<Sample[]>('/api/samples');
export const listImageIds = () => json<string[]>('/api/images');

export function uploadImage(file: File) {
  const body = new FormData();
  body.append('file', file);
  return json<UploadResponse>('/api/images', { method: 'POST', body });
}

export const openSample = (id: string) =>
  json<UploadResponse>(`/api/samples/${id}`, { method: 'POST' });

export const deleteImage = (id: string) => send(`/api/images/${id}`, { method: 'DELETE' });

export function processImage(request: {
  operation: string;
  image_id: string;
  second_image_id: string | null;
  params: Params;
}) {
  return json<ProcessResponse>('/api/process', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  });
}

export const sampleUrl = (id: string) => `/api/samples/${id}/view`;

/** Address of an image for display. Without a size it has all of its pixels. */
export const viewUrl = (id: string, size?: number) =>
  `/api/images/${id}/view${size ? `?size=${size}` : ''}`;

const histograms = new Map<string, Promise<Histogram>>();

export function getHistogram(id: string): Promise<Histogram> {
  let request = histograms.get(id);
  if (!request) {
    request = json<Histogram>(`/api/images/${id}/histogram`);
    request.catch(() => histograms.delete(id));
    histograms.set(id, request);
  }
  return request;
}

/** Download an image. Fetched first, so that an error can be shown properly. */
export async function saveImage(id: string, format: SaveFormat, quality: number) {
  const response = await send(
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
