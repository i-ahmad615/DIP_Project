import { openPage } from './address';
import { signOut } from './api/client';
import { endSession } from './session';
import { useStore } from './store';

/** Log out. Several people may use the same computer, so nothing is left behind. */
export async function leave(notice: 'idle' | null = null) {
  // Some pages would ask for an image as soon as there is none.
  openPage('workspace', { replace: true });
  await useStore.getState().clear();
  await signOut(notice === 'idle').catch(() => undefined);
  endSession(notice);
}
