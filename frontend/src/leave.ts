import { signOut } from './api/client';
import { useSession } from './session';
import { useStore } from './store';

/** Log out. Several people may use the same computer, so nothing is left behind. */
export async function leave(notice: 'idle' | null = null) {
  await useStore.getState().clear();
  await signOut(notice === 'idle').catch(() => undefined);
  useSession.setState({ name: null, admin: false, notice });
}
