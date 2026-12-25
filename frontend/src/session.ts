import { create } from 'zustand';
import { persist } from 'zustand/middleware';

/** Who somebody is. Only the name is known when the server uses no accounts. */
export interface Person {
  id: number | null;
  /** Several people can have the same name. */
  name: string;
  /** What the person logs in with. The first administrator may have none. */
  email: string | null;
  admin: boolean;
}

interface Session extends Omit<Person, 'name'> {
  /** Null when nobody is logged in. */
  name: string | null;
  /** Administrators see the pages "Users" and "Activity". The server checks this as well. */
  admin: boolean;
  /** Whether the server uses accounts. Remembered from the last visit. */
  hasAccounts: boolean;
  /** Whether the server can send codes by email, which signing up needs. */
  hasEmails: boolean;
  /** Whether only administrators can use the site right now. */
  maintenance: boolean;
  /** Without any use for so many minutes, the person is logged out. */
  idleMinutes: number;
  /** When somebody has last used the page, in any tab. */
  used: number;
  /** When the server was last told that the page is still used. */
  reported: number;
  /** When the server ends this session in any case. */
  ends: number | null;
  /**
   * Why the login page is shown again: the server ended the session, nobody used the page,
   * or the account was deleted. In the first case the images are still there after logging in.
   */
  notice: 'expired' | 'idle' | 'deleted' | null;
}

const STORAGE = 'image-session';
const NOBODY = { id: null, name: null, email: null, admin: false };

export const useSession = create<Session>()(
  persist(
    (): Session => ({
      ...NOBODY,
      hasAccounts: true,
      hasEmails: true,
      maintenance: false,
      idleMinutes: 60,
      used: Date.now(),
      reported: 0,
      ends: null,
      notice: null,
    }),
    { name: STORAGE, version: 2 },
  ),
);

export function beginSession({ id, name, email, admin }: Person) {
  const now = Date.now();
  useSession.setState({
    id, name, email, admin, used: now, reported: now, ends: null, notice: null,
  });
}

/** Back to the login page. By itself, the server ends sessions that are too old. */
export function endSession(notice: Session['notice'] = 'expired') {
  if (useSession.getState().name !== null) useSession.setState({ ...NOBODY, notice });
}

/** Whether this person cannot use the site, because it is under maintenance. */
export const useClosed = () => useSession((state) => state.maintenance && !state.admin);

/** When this person is logged out without any further use, or null without accounts. */
export function idleEnd(): number | null {
  const { name, hasAccounts, idleMinutes, used } = useSession.getState();
  return name !== null && hasAccounts ? used + idleMinutes * 60_000 : null;
}

// Signing out in one tab signs out in all of them.
window.addEventListener('storage', (event) => {
  if (event.key === STORAGE || event.key === null) void useSession.persist.rehydrate();
});
