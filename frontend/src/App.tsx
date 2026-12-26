import { Loader } from '@mantine/core';
import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { isSignInPage, openPage, titleOf, useAddress } from './address';
import classes from './App.module.css';
import { Maintenance } from './components/Maintenance';
import { NotFound } from './components/NotFound';
import { SignIn } from './components/SignIn';
import { loadApplication } from './loadApplication';
import { PROJECT } from './project';
import { pageOf, readSent } from './sentCode';
import { useClosed, useSession } from './session';
import { useStore } from './store';

const Application = lazy(loadApplication);

/** Lead to the login page first, and afterwards to the page that somebody asked for. */
function useDetour(signedIn: boolean) {
  const page = useAddress((state) => state.page);
  const next = useAddress((state) => state.next);
  const wasSignedIn = useRef(false);

  useEffect(() => {
    if (page === null) return;
    if (signedIn && isSignInPage(page)) openPage(next ?? 'workspace', { replace: true });
    if (!signedIn && !isSignInPage(page)) {
      // After logging out, the next person starts from the beginning.
      const goesOn = !wasSignedIn.current || useSession.getState().notice === 'expired';
      const sent = readSent();
      openPage(sent ? pageOf(sent) : 'login', { replace: true, next: goesOn ? page : null });
    }
    wasSignedIn.current = signedIn;
  }, [signedIn, page, next]);
}

export function App() {
  const signedIn = useSession((state) => state.name !== null);
  const signedOut = useSession((state) => state.name === null && state.notice !== 'expired');
  const closed = useClosed();
  const page = useAddress((state) => state.page);
  const clear = useStore((state) => state.clear);
  const [asksLogin, setAsksLogin] = useState(false);
  useDetour(signedIn);

  // Also when it happened in another tab, or when a closed tab left images behind.
  useEffect(() => {
    if (signedOut) void clear();
  }, [signedOut, clear]);

  const isLogin = asksLogin && !signedIn;
  const title = page === null ? 'Page not found' : closed && !isLogin ? 'Under maintenance' : titleOf(page);
  useEffect(() => {
    document.title = `${title} | ${PROJECT.shortTitle}`;
  }, [title]);

  if (!signedIn) {
    if (page === null) return <NotFound />;
    if (closed && !asksLogin) return <Maintenance onLogin={() => setAsksLogin(true)} />;
    return <SignIn />;
  }
  return (
    <>
      <div className="daylight" />
      <Suspense
        fallback={
          <div className={classes.message}>
            <Loader role="status" aria-label="Loading" />
          </div>
        }
      >
        <Application />
      </Suspense>
    </>
  );
}
