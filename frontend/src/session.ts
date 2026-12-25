import { create } from 'zustand';
import { persist } from 'zustand/middleware';

interface Session {
  /** The name given at sign-in, or null when nobody is signed in. */
  name: string | null;
  /** Whether the server asks for the class password. Remembered from the last visit. */
  needsPassword: boolean;
  /** The server ended the session, so the person has to sign in again. */
  expired: boolean;
}

/** The name stays in this browser. The server only checks the password. */
export const useSession = create<Session>()(
  persist((): Session => ({ name: null, needsPassword: true, expired: false }), {
    name: 'image-session',
    version: 1,
  }),
);

export function endSession() {
  if (useSession.getState().name !== null) useSession.setState({ name: null, expired: true });
}
