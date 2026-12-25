import { Button, Loader } from '@mantine/core';
import { Dropzone } from '@mantine/dropzone';
import { lazy, Suspense, useEffect } from 'react';
import classes from './App.module.css';
import { AboutView } from './components/AboutView';
import { CompareView } from './components/CompareView';
import { DROP_TYPES, EmptyState } from './components/EmptyState';
import { Header } from './components/Header';
import { HistogramPanel } from './components/HistogramPanel';
import { HistoryStrip } from './components/HistoryStrip';
import { InfoPanel } from './components/InfoPanel';
import { SettingsPanel } from './components/SettingsPanel';
import { SignIn } from './components/SignIn';
import { TechniqueNav } from './components/TechniqueNav';
import { UsersView } from './components/UsersView';
import { useBefore, Viewer } from './components/Viewer';
import { currentSession } from './api/client';
import { endSession, useSession } from './session';
import { findEntry, useStore, type Entry } from './store';

// Brings its own library for formulas, so it is loaded when it is needed.
const ExplainView = lazy(() => import('./components/explain/ExplainView'));

function Workspace({ entry }: { entry: Entry }) {
  const comparison = useBefore();
  return (
    <main className={`${classes.workspace} glass`}>
      <TechniqueNav />
      <div className={classes.center}>
        <Viewer entry={entry} comparison={comparison} />
        <HistogramPanel entry={entry} before={comparison.before} />
      </div>
      <aside className={classes.side}>
        <SettingsPanel />
        <InfoPanel entry={entry} before={comparison.before} />
      </aside>
    </main>
  );
}

function View({ entry }: { entry: Entry | null }) {
  const view = useStore((state) => state.view);
  const admin = useSession((state) => state.admin);
  if (view === 'users' && admin) return <main className={`${classes.page} glass`}><UsersView /></main>;
  if (view === 'about') return <main className={`${classes.page} glass`}><AboutView /></main>;
  if (!entry) {
    return <main className={`${classes.page} glass`} data-centered><EmptyState /></main>;
  }
  if (view === 'compare') return <main className={`${classes.compare} glass`}><CompareView /></main>;
  if (view !== 'explain') return <Workspace entry={entry} />;
  return (
    <Suspense fallback={<div className={classes.waiting}><Loader aria-label="Loading" /></div>}>
      <ExplainView />
    </Suspense>
  );
}

function Application() {
  const status = useStore((state) => state.status);
  const start = useStore((state) => state.start);
  const view = useStore((state) => state.view);
  const presenting = useStore((state) => state.presenting);
  const upload = useStore((state) => state.upload);
  const entry = useStore((state) => findEntry(state.entries, state.selectedId));

  useEffect(() => void start(), [start]);

  // The rights can have changed since the last visit, or the session has ended.
  useEffect(() => {
    if (!useSession.getState().hasAccounts) return;
    currentSession().then(
      ({ accounts, user }) => {
        if (user) useSession.setState({ name: user.username, admin: user.admin });
        else if (accounts) endSession();
      },
      () => undefined,
    );
  }, []);

  if (status === 'offline') {
    return (
      <div className={classes.message}>
        <main className={`${classes.offline} glass`}>
          <h1>The server is not responding</h1>
          <p className="muted">
            Try again in a moment. If the application runs on your own computer, start it
            with <code>python run.py</code> in the project folder.
          </p>
          <Button onClick={() => void start()}>Try again</Button>
        </main>
      </div>
    );
  }
  if (status === 'loading') {
    return (
      <div className={classes.message}>
        <Loader role="status" aria-label="Loading" />
      </div>
    );
  }

  return (
    <div className={classes.app}>
      {!presenting && <Header entry={entry} />}
      <View entry={entry} />
      {entry && (view === 'workspace' || view === 'compare') && <HistoryStrip />}
      <Dropzone.FullScreen
        active={view !== 'about' && view !== 'users'}
        accept={DROP_TYPES}
        onDrop={(files) => void upload(files)}
        classNames={{ fullScreen: classes.dropPage, root: classes.dropArea }}
      >
        <div className={classes.dropHint}>Drop images to upload them</div>
      </Dropzone.FullScreen>
    </div>
  );
}

export function App() {
  const signedIn = useSession((state) => state.name !== null);
  const signedOut = useSession((state) => state.name === null && !state.expired);
  const clear = useStore((state) => state.clear);

  // Also when it happened in another tab, or when a closed tab left images behind.
  useEffect(() => {
    if (signedOut) void clear();
  }, [signedOut, clear]);

  return signedIn ? <Application /> : <SignIn />;
}
