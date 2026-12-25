import { Loader } from '@mantine/core';
import { lazy, Suspense, useEffect } from 'react';
import classes from './App.module.css';
import { SignIn } from './components/SignIn';
import { loadApplication } from './loadApplication';
import { useSession } from './session';
import { useStore } from './store';

const Application = lazy(loadApplication);

export function App() {
  const signedIn = useSession((state) => state.name !== null);
  const signedOut = useSession((state) => state.name === null && state.notice !== 'expired');
  const clear = useStore((state) => state.clear);

  // Also when it happened in another tab, or when a closed tab left images behind.
  useEffect(() => {
    if (signedOut) void clear();
  }, [signedOut, clear]);

  if (!signedIn) return <SignIn />;
  return (
    <Suspense
      fallback={
        <div className={classes.message}>
          <Loader role="status" aria-label="Loading" />
        </div>
      }
    >
      <Application />
    </Suspense>
  );
}
