import { signOut } from './api/client';
import { endSession } from './session';

/**
 * Log out. The login page appears at once, and the server finishes its part meanwhile.
 * Several people may use the same computer, so nothing is left behind, see App.
 */
export function leave(notice: 'idle' | null = null) {
  void signOut(notice === 'idle');
  endSession(notice);
}
