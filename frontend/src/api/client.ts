import { endSession, useSession } from '../session';
import { fitUpload } from './fitUpload';
import {
  addHistory, forgetAll, historyOf, previewUrl, remember, shownOf, type Shown, type Step,
} from './history';
import type { Proof } from '../robot';
import type {
  ActivityGroup,
  ActivityPage,
  ExplainRequest,
  Figure,
  Histogram,
  ImageInfo,
  NewImage,
  Operation,
  ProcessRequest,
  ProcessResponse,
  Sample,
  SaveFormat,
  SessionInfo,
  User,
} from './types';

/** The server could not be reached at all, as opposed to refusing a request. */
export class OfflineError extends Error {
  constructor() {
    super('The server is not responding. Try again in a moment.');
  }
}

/**
 * The person has to log in first, or the site is under maintenance. Another page then takes
 * the place of this one and says so.
 */
export class LockedOutError extends Error {}

/** The server no longer has an image that the request is about. */
class LostImageError extends Error {}

/** Ends together with everything that the person who is here now has asked for. */
let visit = new AbortController();

/** Stop all requests, so that no late answer for one person reaches the next one. */
export function endVisit() {
  visit.abort(new LockedOutError());
  visit = new AbortController();
}

// In all tabs at once. After a session that has expired, the same person can go on.
useSession.subscribe(({ name, notice }, before) => {
  if (before.name !== null && name === null && notice !== 'expired') endVisit();
});

/** What the work brings, unless it was stopped in the meantime. */
async function unlessStopped<T>(signal: AbortSignal, work: Promise<T>): Promise<T> {
  try {
    const result = await work;
    signal.throwIfAborted();
    return result;
  } catch (error) {
    // Not all browsers pass on the reason.
    throw signal.aborted ? signal.reason : error;
  }
}

async function send(path: string, init?: RequestInit): Promise<Response> {
  const signal = init?.signal ?? visit.signal;
  let response: Response;
  try {
    response = await fetch(path, { ...init, signal });
  } catch {
    throw signal.aborted ? signal.reason : new OfflineError();
  }
  return checked(response, signal);
}

/** The response, or what went wrong as an error. */
async function checked(response: Response, signal: AbortSignal): Promise<Response> {
  if (response.ok) return response;
  // The development proxy answers with an empty 5xx when the server is down.
  const body = await response.json().catch(() => null);
  signal.throwIfAborted();
  if (response.status === 401) {
    endSession();
    throw new LockedOutError(body?.detail);
  }
  if (body?.maintenance) {
    useSession.setState({ maintenance: true });
    throw new LockedOutError(body.detail);
  }
  if (response.status === 410) throw new LostImageError(body?.detail);
  if (typeof body?.detail === 'string') throw new Error(body.detail);
  if (response.status >= 502) throw new OfflineError();
  if (response.status === 500 && body === null) throw new OfflineError();
  throw new Error('The server could not complete this request.');
}

/**
 * Send a file, and tell which part of it was sent, from 0 to 1. With ``fetch``, a page cannot
 * know that.
 */
async function sendFile(
  path: string,
  body: FormData,
  onProgress: (part: number) => void,
  signal: AbortSignal,
): Promise<Response> {
  signal.throwIfAborted();
  const response = await new Promise<Response>((resolve, reject) => {
    const request = new XMLHttpRequest();
    const stop = () => request.abort();
    signal.addEventListener('abort', stop);
    request.open('POST', path);
    request.responseType = 'blob';
    request.upload.onprogress = ({ loaded, total }) => {
      if (total > 0) onProgress(loaded / total);
    };
    request.upload.onload = () => onProgress(1);
    request.onload = () => resolve(new Response(request.response, { status: request.status }));
    request.onerror = () => reject(new OfflineError());
    request.onabort = () => reject(signal.aborted ? signal.reason : new OfflineError());
    request.onloadend = () => signal.removeEventListener('abort', stop);
    request.send(body);
  });
  return checked(response, signal);
}

const asJson = (method: string, body: object): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
});

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  const signal = init?.signal ?? visit.signal;
  const response = await send(path, { ...init, signal });
  return unlessStopped(signal, response.json() as Promise<T>);
}

/** When the last logout began, for all tabs, as long as the server has not answered it. */
const LOGOUT = 'image-logout';
/** Milliseconds after which nobody waits for that answer anymore. */
const LONGEST_LOGOUT = 8000;

/**
 * Log out on the server, which then also deletes the images. This goes on when the tab is
 * closed. Idle means that nobody used the page. This is written into the activity log.
 */
export async function signOut(idle: boolean) {
  const began = String(Date.now());
  localStorage.setItem(LOGOUT, began);
  await fetch(`/api/session${idle ? '?idle=true' : ''}`, {
    method: 'DELETE',
    keepalive: true,
    signal: AbortSignal.timeout(LONGEST_LOGOUT),
  }).catch(() => undefined); // Without a connection, the session ends by itself.
  if (localStorage.getItem(LOGOUT) === began) localStorage.removeItem(LOGOUT);
}

/** The answer to a logout deletes the cookie, so it must not come after the next login. */
async function afterLogout() {
  const isWaiting = () => {
    const waited = Date.now() - Number(localStorage.getItem(LOGOUT));
    return waited >= 0 && waited < LONGEST_LOGOUT;
  };
  while (isWaiting()) await new Promise((resolve) => setTimeout(resolve, 50));
}

/** Who is signed in. Asking this also tells the server that the page is still used. */
export async function currentSession() {
  await afterLogout();
  return json<SessionInfo>('/api/session');
}

export const isUnderMaintenance = async () =>
  (await json<{ maintenance: boolean }>('/api/status')).maintenance;

export const switchMaintenance = (on: boolean) =>
  json<{ maintenance: boolean }>('/api/maintenance', asJson('PUT', { on }));

export async function signIn(email: string, password: string) {
  await afterLogout();
  return json<User>('/api/session', asJson('POST', { email, password }));
}

export type CodePurpose = 'signup' | 'reset';

/** For the check "I'm not a robot". */
export const newPuzzle = () =>
  json<{ puzzle: string; count: number; bits: number }>('/api/puzzle');

/** Have a code sent by email. The ticket is needed to use it. New people also have a name. */
export const askForCode = (
  purpose: CodePurpose,
  person: { email: string; name?: string; proof: Proof },
) => json<{ ticket: string }>(`/api/${purpose}`, asJson('POST', person));

/** Finish with the code. This also signs in. */
export async function confirmCode(
  purpose: CodePurpose,
  details: { ticket: string; code: string; password: string },
) {
  await afterLogout();
  return json<User>(`/api/${purpose}/confirm`, asJson('POST', details));
}

export const changeOwnName = (name: string) =>
  json<User>('/api/account', asJson('PATCH', { name }));

/** Ends the sessions of this person on all other devices. */
export const changeOwnPassword = (current: string, password: string) =>
  json<User>('/api/account/password', asJson('POST', { current, password }));

export const deleteOwnAccount = (password: string) =>
  send('/api/account/delete', asJson('POST', { password }));

export const listUsers = () => json<User[]>('/api/users');

export const addUser = (user: Pick<User, 'name' | 'admin'> & { email: string; password: string }) =>
  json<User>('/api/users', asJson('POST', user));

export const changeUser = (
  id: number,
  change: { password?: string; admin?: boolean; email?: string },
) =>
  json<User>(`/api/users/${id}`, asJson('PATCH', change));

export const deleteUser = (id: number) => send(`/api/users/${id}`, { method: 'DELETE' });

/** One page of the activity log, newest first. */
export function listActivity(
  filter: { page: number; size: number; group: ActivityGroup | null; search: string },
  signal: AbortSignal,
) {
  const { page, size, group, search } = filter;
  const query = new URLSearchParams({ page: String(page), size: String(size), search });
  if (group) query.set('group', group);
  return json<ActivityPage>(`/api/activity?${query}`, { signal });
}

/** Delete the whole log. */
export const clearActivity = () => send('/api/activity', { method: 'DELETE' });

let limitRequest: Promise<number | null> | null = null;

/** The most bytes of files that one request may carry, or null for no limit. */
export function requestLimit(): Promise<number | null> {
  if (!limitRequest) {
    limitRequest = json<{ request_files: number | null }>('/api/limits').then(
      (limits) => limits.request_files,
    );
    limitRequest.catch(() => {
      limitRequest = null;
    });
  }
  return limitRequest;
}

/** The server takes this many steps in one request. */
const MAX_STEPS = 40;

/** Send a request about images. If the server lost them, have them made again. */
async function sendAbout(
  imageIds: string[],
  path: string,
  fields: Record<string, string> | null = null,
  signal = visit.signal,
): Promise<Response> {
  const form = new FormData();
  for (const [name, value] of Object.entries(fields ?? {})) form.append(name, value);
  try {
    return await send(path, { signal, ...(fields && { method: 'POST', body: form }) });
  } catch (error) {
    if (!(error instanceof LostImageError)) throw error;
  }

  const history = historyOf(imageIds);
  const uploads = history.filter((step) => 'file' in step);
  const size = uploads.reduce((sum, step) => sum + step.file.size, 0);
  const limit = uploads.length > 0 ? await requestLimit() : null;
  const separate = limit !== null && size > limit;
  const files: Step[][] = separate ? uploads.map((step) => [step]) : [];
  const others = separate ? history.filter((step) => !('file' in step)) : history;
  const parts: Step[][] = [];
  for (let i = 0; i < others.length; i += MAX_STEPS) parts.push(others.slice(i, i + MAX_STEPS));
  addHistory(form, parts.pop() ?? []);
  const repeat = () => send(path, { method: 'POST', body: form, signal });
  if (files.length + parts.length === 0) return repeat();

  // Too much for one request, so the files go first, one at a time. They can reach
  // different copies of the server, so this is repeated until one copy has them all.
  for (const round of [files, files, files.toReversed()]) {
    try {
      for (const steps of [...round, ...parts]) {
        const part = new FormData();
        addHistory(part, steps);
        await send('/api/restore', { method: 'POST', body: part, signal });
      }
      return await repeat();
    } catch (error) {
      if (!(error instanceof LostImageError)) throw error;
    }
  }
  return repeat();
}

/** The techniques and samples. A ready-made file, so it does not wait for Python. */
export const loadCatalog = () =>
  json<{ operations: Operation[]; samples: Sample[] }>('/start/catalog.json');

/** Separate the details of a new image from what the screen shows of it. */
async function unpack({ histogram, preview, ...image }: NewImage) {
  const blob = preview === null ? null : await (await fetch(preview)).blob();
  const shown: Shown = { histogram, preview: blob };
  return { image: image as ImageInfo, shown };
}

/**
 * Upload a file, or a smaller copy of it when the server cannot take it whole. Tells which
 * part was sent, or null while the smaller copy is made.
 */
export async function uploadImage(original: File, onProgress: (part: number | null) => void) {
  const { signal } = visit;
  const limit = await requestLimit();
  const reduced = limit !== null && original.size > limit;
  onProgress(reduced ? null : 0);
  // Copied into memory, because a phone may take back access to the file.
  const file = reduced
    ? await fitUpload(original, limit)
    : new File([await original.arrayBuffer()], original.name, { type: original.type });
  const body = new FormData();
  body.append('file', file);
  const response = await sendFile('/api/images', body, onProgress, signal);
  const { image, shown } = await unlessStopped(signal, response.json().then(unpack));
  remember([image.id], { file }, [shown]);
  return { image, reduced };
}

export async function openSample(sample: string) {
  const { signal } = visit;
  const answer = json<NewImage>(`/api/samples/${sample}`, { method: 'POST' });
  const { image, shown } = await unlessStopped(signal, answer.then(unpack));
  remember([image.id], { sample }, [shown]);
  return image;
}

export const deleteImage = (id: string) => send(`/api/images/${id}`, { method: 'DELETE' });

export async function processImage(request: ProcessRequest) {
  const { signal } = visit;
  const inputs = [request.image_id, request.second_image_id].filter((id) => id !== null);
  const fields = { request: JSON.stringify(request) };
  const response = await sendAbout(inputs, '/api/process', fields, signal);
  const result = await unlessStopped(signal, response.json() as Promise<ProcessResponse>);
  const unpacked = Promise.all(result.outputs.map((output) => unpack(output.image)));
  const images = await unlessStopped(signal, unpacked);
  remember(images.map(({ image }) => image.id), { process: request }, images.map(({ shown }) => shown));
  const outputs = result.outputs.map(({ label }, index) => ({ label, image: images[index].image }));
  return { ...result, outputs };
}

/** Have a few pixels of a result worked out step by step. */
export async function explainPixels(request: ExplainRequest): Promise<Figure> {
  const inputs = [request.image_id, request.second_image_id].filter((id) => id !== null);
  const response = await sendAbout(inputs, '/api/explain', { request: JSON.stringify(request) });
  return response.json();
}

export const sampleUrl = (id: string) => `/start/${id}.jpg`;

/** Address of a light preview, or of the exact pixels when there is no size. */
export const viewUrl = (id: string, size?: number) =>
  `/api/images/${id}/view${size ? `?size=${size}` : ''}`;

/** Longest side of the previews that the server sends along with new images. */
export const PREVIEW_SIZE = 1600;

/** Address of a view that is already in the browser, if it is large enough. */
export const localView = (id: string, size?: number) =>
  size && size <= PREVIEW_SIZE ? previewUrl(id) : undefined;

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
  const shown = shownOf(id);
  if (shown) return Promise.resolve(shown.histogram);
  let request = histograms.get(id);
  if (!request) {
    request = sendAbout([id], `/api/images/${id}/histogram`).then((response) => response.json());
    request.catch(() => histograms.delete(id));
    histograms.set(id, request);
  }
  return request;
}

/** Remove every image from this browser, also those of tabs that were closed. */
export async function forgetImages() {
  for (const view of restoredViews.values()) void view.then(URL.revokeObjectURL, () => undefined);
  restoredViews.clear();
  histograms.clear();
  await forgetAll();
}

/** The content of a response, and meanwhile the part of it that has arrived, from 0 to 1. */
async function receive(response: Response, onProgress: (part: number) => void): Promise<Blob> {
  const size = Number(response.headers.get('X-File-Size'));
  if (!response.body || !size) return response.blob();
  const pieces: Uint8Array<ArrayBuffer>[] = [];
  const reader = response.body.getReader();
  for (let received = 0; ;) {
    const { done, value } = await reader.read();
    if (done) break;
    pieces.push(value);
    received += value.length;
    onProgress(Math.min(1, received / size));
  }
  return new Blob(pieces, { type: response.headers.get('Content-Type') ?? '' });
}

/**
 * Download an image. Fetched first, so that an error can be shown properly. Tells which part
 * has arrived.
 */
export async function saveImage(
  id: string,
  format: SaveFormat,
  quality: number,
  onProgress: (part: number) => void,
) {
  const { signal } = visit;
  const address = `/api/images/${id}/download?format=${format}&quality=${quality}`;
  const response = await sendAbout([id], address, null, signal);
  const header = response.headers.get('Content-Disposition') ?? '';
  const encoded = header.split("filename*=UTF-8''")[1];
  const filename = encoded ? decodeURIComponent(encoded) : `image.${format}`;

  let content: Blob;
  try {
    content = await unlessStopped(signal, receive(response, onProgress));
  } catch {
    throw signal.aborted ? signal.reason : new OfflineError();
  }
  const url = URL.createObjectURL(content);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
  return filename;
}
