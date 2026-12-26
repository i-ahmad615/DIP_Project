/** The server also refuses passwords that are easy to guess. */
export const MIN_PASSWORD = 8;
export const PASSWORD_RULE = `At least ${MIN_PASSWORD} characters, and hard to guess`;

/** What is wrong with a new password, which has to be typed twice, and in which field. */
export function problemWith(password: string, again: string) {
  if (password.length < MIN_PASSWORD) {
    return { field: 'password', text: `Use at least ${MIN_PASSWORD} characters.` } as const;
  }
  if (!again) return { field: 'again', text: 'Enter the password again.' } as const;
  if (again !== password) return { field: 'again', text: 'The passwords do not match.' } as const;
  return null;
}
