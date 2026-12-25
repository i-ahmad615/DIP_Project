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
export class LostImageError extends Error {}

/** It cannot work the way it is, such as a file that is too large, or settings that do not fit. */
export class RefusedError extends Error {}

/** Whether the same thing can work the next time. */
export const canRetry = (error: unknown) =>
  !(error instanceof RefusedError || error instanceof LostImageError);

export const textOf = (error: unknown) => (error instanceof Error ? error.message : String(error));
