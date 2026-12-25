import { Button, Modal } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { useEffect, useState } from 'react';
import { currentSession } from '../api/client';
import { leave } from '../leave';
import { endSession, idleEnd, useSession } from '../session';
import classes from './UsersView.module.css';

/** So long before the end, the page asks whether somebody is still there. */
const WARNING = 2 * 60_000;
/** While the page is used, the server hears about it this often. It waits for 5 minutes. */
const REPORT = 4 * 60_000;
const RETRY = 60_000;
const SIGNS = ['pointerdown', 'pointermove', 'keydown', 'wheel', 'touchstart'] as const;

/** Tell the server that somebody is here, and learn who that is and how long it lasts. */
async function report() {
  useSession.setState({ reported: Date.now() });
  try {
    const session = await currentSession();
    if (session.user) {
      useSession.setState({
        name: session.user.username,
        admin: session.user.admin,
        hasEmails: session.emails,
        idleMinutes: session.idle_minutes,
        ends: Date.now() + session.seconds_left * 1000,
      });
    } else if (session.accounts) {
      endSession();
    }
  } catch {
    useSession.setState({ reported: Date.now() - REPORT + RETRY });
  }
}

let leaving = false;

/** Whether nobody used the page for too long. Then the person is logged out. */
function leaveWhenIdle(): boolean {
  const end = idleEnd();
  if (end === null || Date.now() < end) return false;
  if (!leaving) {
    leaving = true;
    void leave('idle').finally(() => {
      leaving = false;
    });
  }
  return true;
}

function noteUse() {
  if (leaveWhenIdle()) return;
  const { used } = useSession.getState();
  const end = idleEnd();
  // During the warning, only its button counts.
  if (end !== null && end - Date.now() > WARNING && Date.now() - used > 10_000) {
    useSession.setState({ used: Date.now() });
  }
}

function stay() {
  if (leaveWhenIdle()) return;
  useSession.setState({ used: Date.now() });
  void report();
}

const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;

/** Logs out by itself after some time without any use, and asks shortly before. */
export function SessionTimer() {
  const [left, setLeft] = useState<number | null>(null);
  const idleMinutes = useSession((state) => state.idleMinutes);

  useEffect(() => {
    let warned = false;

    function check() {
      if (leaveWhenIdle()) return;
      const now = Date.now();
      const { used, reported, ends } = useSession.getState();
      const end = idleEnd();
      if (end === null) return;
      setLeft(end - now <= WARNING ? Math.ceil((end - now) / 1000) : null);
      // Another tab may have done it already.
      if (used > reported && now - reported > REPORT) void report();
      if (ends !== null && now >= ends) endSession();
      if (ends !== null && ends - now <= WARNING && !warned) {
        warned = true;
        notifications.show({
          title: 'You have to log in again soon',
          message: 'Every login ends after 8 hours. Your images will still be here afterwards.',
          autoClose: false,
        });
      }
    }

    // Opening the page again is a sign of use, unless it comes too late.
    if (!leaveWhenIdle()) stay();
    const timer = setInterval(check, 1000);
    // A computer that wakes up has not counted the time.
    document.addEventListener('visibilitychange', check);
    for (const sign of SIGNS) window.addEventListener(sign, noteUse, { passive: true, capture: true });
    return () => {
      clearInterval(timer);
      document.removeEventListener('visibilitychange', check);
      for (const sign of SIGNS) window.removeEventListener(sign, noteUse, { capture: true });
    };
  }, []);

  return (
    <Modal
      opened={left !== null}
      onClose={stay}
      centered
      title="Are you still there?"
      classNames={{ content: 'glass-window', header: classes.windowHeader }}
      overlayProps={{ color: '#3a1c0c', backgroundOpacity: 0.2, blur: 3 }}
      withCloseButton={false}
      attributes={{ header: { role: 'presentation' } }}
    >
      <p className={classes.question}>
        Nobody has used this page for almost {idleMinutes} minutes. You will be logged out and your
        images will be deleted in{' '}
        <strong className="tabular" role="timer">{clock(left ?? 0)}</strong>.
      </p>
      <div className={classes.buttons}>
        <Button variant="default" onClick={() => void leave()}>Log out now</Button>
        <Button data-autofocus onClick={stay}>Stay logged in</Button>
      </div>
    </Modal>
  );
}
