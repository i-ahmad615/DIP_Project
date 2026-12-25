import { create } from 'zustand';
import { persist } from 'zustand/middleware';

interface Session {
  /** The username, or the name that was typed in when there are no accounts. */
  name: string | null;
  /** Administrators see the pages "Users" and "Activity". The server checks this as well. */
  admin: boolean;
  /** Whether the server uses accounts. Remembered from the last visit. */
  hasAccounts: boolean;
  /** Whether the server can send codes by email, which signing up needs. */
  hasEmails: boolean;
  /** Without any use for so many minutes, the person is logged out. */
  idleMinutes: number;
  /** When somebody has last used the page, in any tab. */
  used: number;
  /** When the server was last told that the page is still used. */
  reported: number;
  /** When the server ends this session in any case. */
  ends: number | null;
  /**
   * Why the login page is shown again: the server ended the session, or nobody
   * used the page. In the first case the images are still there after logging in.
   */
  notice: 'expired' | 'idle' | null;
}

const STORAGE = 'image-session';

export const useSession = create<Session>()(
  persist(
    (): Session => ({
      name: null,
      admin: false,
      hasAccounts: true,
      hasEmails: true,
      idleMinutes: 60,
      used: Date.now(),
      reported: 0,
      ends: null,
      notice: null,
    }),
    { name: STORAGE, version: 2 },
  ),
);

export function beginSession(name: string, admin: boolean) {
  const now = Date.now();
  useSession.setState({ name, admin, used: now, reported: now, ends: null, notice: null });
}

/** The server does not know this session anymore. */
export function endSession() {
  if (useSession.getState().name !== null) {
    useSession.setState({ name: null, admin: false, notice: 'expired' });
  }
}

/** When this person is logged out without any further use, or null without accounts. */
export function idleEnd(): number | null {
  const { name, hasAccounts, idleMinutes, used } = useSession.getState();
  return name !== null && hasAccounts ? used + idleMinutes * 60_000 : null;
}

// Signing out in one tab signs out in all of them.
window.addEventListener('storage', (event) => {
  if (event.key === STORAGE || event.key === null) void useSession.persist.rehydrate();
});
