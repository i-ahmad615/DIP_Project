import { notifications } from '@mantine/notifications';
import { createElement } from 'react';
import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';
import { openPage, useAddress, type Page, type View } from './address';
import * as api from './api/client';
import { canRetry, LockedOutError, textOf } from './api/errors';
import { forget, isKnown, recall } from './api/history';
import type { Condition, ImageInfo, Operation, Param, Params, Sample } from './api/types';
import { Problem } from './components/Problem';
import { followTechnique, followUpload } from './progress';
import { useSession } from './session';

/** How a result was made. */
export interface Origin {
  runId: string;
  operationId: string;
  params: Params;
  inputId: string;
  secondId: string | null;
  notes: string[];
  elapsedMs: number;
}

/** An uploaded image, or a result when it has an origin. */
export interface Entry {
  image: ImageInfo;
  title: string;
  detail: string;
  origin: Origin | null;
}

export const MAX_COMPARE = 4;

/** Pages that have nothing to show without an image. */
export type ImageView = Extract<View, 'explain' | 'compare'>;
export const needsImage = (page: Page | null): page is ImageView =>
  page === 'explain' || page === 'compare';

/** Pages that work with the images. */
export const worksWithImages = (page: Page | null) => page === 'workspace' || needsImage(page);

interface State {
  status: 'loading' | 'ready' | 'offline';
  operations: Operation[];
  samples: Sample[];
  /** Whose images these are. */
  owner: string | null;
  entries: Entry[];
  /** A page that was asked for when there was no image yet. */
  wanted: ImageView | null;
  /** The image on screen. */
  selectedId: string | null;
  /** The images the next technique is applied to. */
  inputId: string | null;
  secondId: string | null;
  compareIds: string[];
  operationId: string;
  /** Settings the user changed, per technique. */
  params: Record<string, Params>;
  uploading: boolean;
  processing: boolean;
  /** Files above this size are uploaded as a smaller copy. */
  uploadLimit: number | null;
  /** Full screen for a projector, without the header. */
  presenting: boolean;
}

interface Actions {
  start: () => Promise<void>;
  /** Begin to work as this person, without the images of anybody else. */
  enter: (owner: string) => Promise<void>;
  upload: (files: File[], use?: 'input' | 'second') => Promise<void>;
  openSample: (id: string) => Promise<void>;
  apply: () => Promise<void>;
  select: (id: string) => void;
  /** Open a page. Without an image, some only open a window that says so. */
  setView: (view: View) => void;
  setWanted: (view: ImageView | null) => void;
  setPresenting: (presenting: boolean) => void;
  setInput: (id: string) => void;
  setSecond: (id: string | null) => void;
  setOperation: (id: string) => void;
  setParam: (name: string, value: Params[string]) => void;
  resetParams: () => void;
  toggleCompare: (id: string) => void;
  remove: (ids: string[]) => void;
  /** Delete all images and settings, for the next person at this computer. */
  clear: () => Promise<void>;
}

const INITIAL: State = {
  status: 'loading',
  operations: [],
  samples: [],
  owner: null,
  entries: [],
  wanted: null,
  selectedId: null,
  inputId: null,
  secondId: null,
  compareIds: [],
  operationId: 'contrast_stretching',
  params: {},
  uploading: false,
  processing: false,
  uploadLimit: null,
  presenting: false,
};

export function showError(error: unknown, subject?: string) {
  if (error instanceof LockedOutError) return;
  const reason = textOf(error);
  notifications.show({
    color: 'red',
    title: 'Something went wrong',
    message: subject ? `${subject}: ${reason}` : reason,
    autoClose: 7000,
  });
}

/** Messages with a button that sends a file again. They must not be left for the next person. */
const failedUploads = new Set<string>();

/** Like ``showError``, but nobody has to look for the file again. */
function offerUpload(error: unknown, file: File, again: () => void) {
  if (error instanceof LockedOutError || !canRetry(error)) {
    showError(error, file.name);
    return;
  }
  const id = notifications.show({
    color: 'red',
    title: 'Something went wrong',
    message: createElement(Problem, {
      text: `${file.name}: ${textOf(error)}`,
      onRetry: () => {
        notifications.hide(id);
        again();
      },
    }),
    autoClose: 20_000,
    onClose: () => failedUploads.delete(id),
  });
  failedUploads.add(id);
}

/** Everything that refers to these images, without them. */
function without(state: State, ids: string[]): Partial<State> {
  const gone = new Set(ids);
  const entries = state.entries.filter((entry) => !gone.has(entry.image.id));
  const keep = (id: string | null) => (id !== null && !gone.has(id) ? id : null);
  const lastUpload = entries.findLast((entry) => !entry.origin)?.image.id ?? null;
  const inputId = keep(state.inputId) ?? lastUpload ?? entries.at(-1)?.image.id ?? null;
  return {
    entries,
    inputId,
    selectedId: keep(state.selectedId) ?? inputId,
    secondId: keep(state.secondId),
    compareIds: state.compareIds.filter((id) => !gone.has(id)),
  };
}

export const useStore = create<State & Actions>()(
  persist(
    (set, get) => {
      function leaveOut(ids: string[]) {
        set(without(get(), ids));
        if (get().entries.length === 0 && needsImage(useAddress.getState().page)) {
          openPage('workspace', { replace: true });
        }
      }

      function addUpload(image: ImageInfo, use: 'input' | 'second', wanted: ImageView | null) {
        const entry: Entry = { image, title: image.name, detail: 'Original', origin: null };
        const isSecond = use === 'second' && get().inputId !== null;
        set((state) => ({
          entries: [...state.entries, entry],
          wanted: null,
          ...(isSecond ? { secondId: image.id } : { inputId: image.id, selectedId: image.id }),
        }));
        if (isSecond) return;
        openPage(wanted ?? (useAddress.getState().page === 'explain' ? 'explain' : 'workspace'));
      }

      return {
        ...INITIAL,

        start: async () => {
          set({ status: 'loading' });
          // This also wakes the server while the user is still choosing an image.
          // If it fails, the next upload asks again and reports the problem.
          api.requestLimit().then(
            (uploadLimit) => set({ uploadLimit }),
            () => undefined,
          );
          try {
            const [{ operations, samples }] = await Promise.all([api.loadCatalog(), recall()]);
            const ids = get().entries.map((entry) => entry.image.id);
            const missing = ids.filter((id) => !isKnown(id));
            if (missing.length > 0) leaveOut(missing);
            set({ operations, samples, status: 'ready' });
            if (missing.length > 0) {
              notifications.show({
                title: 'Some images are gone',
                message: 'The browser could not keep them when the page was reloaded.',
              });
            }
          } catch {
            set({ status: 'offline' });
          }
        },

        enter: async (owner) => {
          const before = get().owner;
          if (before !== null && before !== owner) {
            // This person has not asked for the page that the other one had open.
            useAddress.setState({ next: null });
            api.endVisit();
          }
          if (before !== owner && get().entries.length > 0) await get().clear();
          set({ owner });
        },

        upload: async (files, use = 'input') => {
          const { wanted } = get();
          const progress = followUpload(files);
          set({ uploading: true });
          for (const [index, file] of files.entries()) {
            try {
              const { image, reduced } = await api.uploadImage(file, (part) =>
                progress.sent(index, part),
              );
              addUpload(image, use, wanted);
              if (reduced) {
                notifications.show({
                  title: 'A smaller copy is used',
                  message: `${file.name} is too large to upload here, so it was turned into a JPG of ${image.width} × ${image.height} pixels.`,
                  autoClose: 9000,
                });
              }
            } catch (error) {
              offerUpload(error, file, () => void get().upload([file], use));
              // Nobody is logged in for the other files.
              if (error instanceof LockedOutError) break;
            }
            progress.next(index);
          }
          progress.end();
          set({ uploading: false });
        },

        openSample: async (id) => {
          set({ uploading: true });
          try {
            addUpload(await api.openSample(id), 'input', null);
          } catch (error) {
            showError(error);
          }
          set({ uploading: false });
        },

        apply: async () => {
          const state = get();
          const operation = currentOperation(state);
          const input = findEntry(state.entries, state.inputId);
          if (!operation || !input || state.processing) return;
          const params = currentParams(state);
          const secondId = needsSecond(operation, params) ? secondImage(state) : null;

          const progress = followTechnique();
          set({ processing: true });
          try {
            const response = await api.processImage({
              operation: operation.id,
              image_id: input.image.id,
              second_image_id: secondId,
              params,
            });
            const runId = response.outputs[0].image.id;
            const results = response.outputs.map(({ label, image }): Entry => ({
              image,
              title: label,
              detail: describeParams(operation, response.params),
              origin: {
                runId,
                operationId: operation.id,
                params: response.params,
                inputId: input.image.id,
                secondId,
                notes: response.notes,
                elapsedMs: response.elapsed_ms,
              },
            }));
            set((current) => ({
              entries: [...current.entries, ...results],
              selectedId: runId,
              // The server may have rounded a value to one that is allowed.
              params: { ...current.params, [operation.id]: response.params },
            }));
            progress.end(true);
          } catch (error) {
            progress.end(false);
            showError(error);
          }
          set({ processing: false });
        },

        select: (id) => {
          const entry = findEntry(get().entries, id);
          if (!entry) return;
          const { origin } = entry;
          if (!origin) {
            set({ selectedId: id, inputId: id });
            return;
          }
          // Bring back the settings that made this result, ready to adjust.
          const inputExists = findEntry(get().entries, origin.inputId) !== null;
          set((state) => ({
            selectedId: id,
            operationId: origin.operationId,
            params: { ...state.params, [origin.operationId]: origin.params },
            ...(inputExists ? { inputId: origin.inputId } : {}),
            ...(findEntry(state.entries, origin.secondId) ? { secondId: origin.secondId } : {}),
          }));
        },

        setView: (view) => {
          const isMissing = needsImage(view) && get().entries.length === 0;
          set({ wanted: isMissing ? view : null });
          if (!isMissing) openPage(view);
        },
        setWanted: (wanted) => set({ wanted }),
        setPresenting: (presenting) => set({ presenting }),
        setInput: (inputId) => set({ inputId }),
        setSecond: (secondId) => set({ secondId }),
        setOperation: (operationId) => set({ operationId }),

        setParam: (name, value) =>
          set((state) => ({
            params: {
              ...state.params,
              [state.operationId]: { ...state.params[state.operationId], [name]: value },
            },
          })),

        resetParams: () =>
          set((state) => {
            const { [state.operationId]: _, ...params } = state.params;
            return { params };
          }),

        toggleCompare: (id) =>
          set((state) => {
            if (state.compareIds.includes(id)) {
              return { compareIds: state.compareIds.filter((other) => other !== id) };
            }
            if (state.compareIds.length >= MAX_COMPARE) {
              notifications.show({
                message: `You can compare up to ${MAX_COMPARE} images. Remove one first.`,
              });
              return state;
            }
            return { compareIds: [...state.compareIds, id] };
          }),

        remove: (ids) => {
          leaveOut(ids);
          forget(ids, get().entries.map((entry) => entry.image.id));
          for (const id of ids) void api.deleteImage(id).catch(() => undefined);
        },

        clear: async () => {
          const ids = get().entries.map((entry) => entry.image.id);
          const { status, operations, samples, uploadLimit } = get();
          failedUploads.forEach((id) => notifications.hide(id));
          set({ ...INITIAL, status, operations, samples, uploadLimit });
          // With accounts, the server deletes the images as a part of the logout.
          if (!useSession.getState().hasAccounts) {
            for (const id of ids) void api.deleteImage(id).catch(() => undefined);
          }
          await api.forgetImages();
        },
      };
    },
    {
      name: 'image-workspace',
      version: 1,
      storage: createJSONStorage(() => sessionStorage),
      partialize: ({ owner, entries, selectedId, inputId, secondId, compareIds, operationId, params }) => ({
        owner, entries, selectedId, inputId, secondId, compareIds, operationId, params,
      }),
    },
  ),
);

export function findEntry(entries: Entry[], id: string | null): Entry | null {
  return entries.find((entry) => entry.image.id === id) ?? null;
}

/** The uploaded image a result goes back to, however many steps there were. */
export function findOriginal(entries: Entry[], entry: Entry): Entry | null {
  let current: Entry | null = entry;
  while (current?.origin) current = findEntry(entries, current.origin.inputId);
  return current;
}

export function currentOperation(state: State): Operation | null {
  return (
    state.operations.find((operation) => operation.id === state.operationId) ??
    state.operations[0] ??
    null
  );
}

/** Defaults, except that resizing starts from the size of the input image. */
function defaultParams(state: State): Params {
  const operation = currentOperation(state);
  if (!operation) return {};
  const params: Params = {};
  for (const param of operation.params) params[param.name] = param.default;
  if (operation.id === 'resize') {
    const input = findEntry(state.entries, state.inputId);
    if (input) {
      params.width = input.image.width;
      params.height = input.image.height;
    }
  }
  return params;
}

export const currentParams = (state: State): Params => ({
  ...defaultParams(state),
  ...state.params[state.operationId],
});

export function hasChangedParams(state: State): boolean {
  const defaults = defaultParams(state);
  return Object.entries(currentParams(state)).some(([name, value]) => value !== defaults[name]);
}

/** The chosen second image, or else the latest upload that is not the input. */
export function secondImage(state: State): string | null {
  if (state.secondId) return state.secondId;
  const other = state.entries.findLast(
    (entry) => !entry.origin && entry.image.id !== state.inputId,
  );
  return other?.image.id ?? null;
}

const allMet = (conditions: Condition[], params: Params) =>
  conditions.every(({ param, values }) => values.includes(params[param]));

export const isVisible = (param: Param, params: Params) => allMet(param.when, params);

export const needsSecond = (operation: Operation, params: Params) =>
  operation.second_image && allMet(operation.second_image_when, params);

function describeParams(operation: Operation, params: Params): string {
  const parts: string[] = [];
  for (const param of operation.params) {
    if (!isVisible(param, params)) continue;
    const value = params[param.name];
    if (param.kind === 'switch') {
      if (value) parts.push(param.label);
    } else if (param.kind === 'choice') {
      const option = param.options.find((item) => item.value === value);
      if (option) parts.push(option.label);
    } else {
      const space = param.unit && param.unit !== '%' ? ' ' : '';
      parts.push(`${param.label} ${value}${space}${param.unit}`);
    }
  }
  return parts.join(', ');
}
