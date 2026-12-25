import { create } from 'zustand';
import { persist } from 'zustand/middleware';

interface Session {
  /** The username, or the name that was typed in when there are no accounts. */
  name: string | null;
  /** Administrators see the page "Users". The server checks this as well. */
  admin: boolean;
  /** Whether the server uses accounts. Remembered from the last visit. */
  hasAccounts: boolean;
  /** Whether the server can send codes by email, which signing up needs. */
  hasEmails: boolean;
  /** The server ended the session, so the person has to sign in again. */
  expired: boolean;
}

const STORAGE = 'image-session';

export const useSession = create<Session>()(
  persist(
    (): Session => ({
      name: null,
      admin: false,
      hasAccounts: true,
      hasEmails: true,
      expired: false,
    }),
    { name: STORAGE, version: 2 },
  ),
);

export function endSession() {
  if (useSession.getState().name !== null) {
    useSession.setState({ name: null, admin: false, expired: true });
  }
}

// Signing out in one tab signs out in all of them.
window.addEventListener('storage', (event) => {
  if (event.key === STORAGE || event.key === null) void useSession.persist.rehydrate();
});
