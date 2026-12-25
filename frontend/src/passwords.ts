/** The server also refuses passwords that are easy to guess. */
export const MIN_PASSWORD = 8;
export const PASSWORD_RULE = `At least ${MIN_PASSWORD} characters, and hard to guess`;
export const TOO_SHORT = `Use at least ${MIN_PASSWORD} characters.`;
