import { Button, Loader } from '@mantine/core';
import { Dropzone } from '@mantine/dropzone';
import { lazy, Suspense, useEffect } from 'react';
import classes from '../App.module.css';
import { AboutView } from './AboutView';
import { ActivityView } from './ActivityView';
import { CompareView } from './CompareView';
import { DROP_TYPES, EmptyState } from './EmptyState';
import { Header } from './Header';
import { HistogramPanel } from './HistogramPanel';
import { HistoryStrip } from './HistoryStrip';
import { ImageNeeded } from './ImageNeeded';
import { InfoPanel } from './InfoPanel';
import { ProfileView } from './ProfileView';
import { SessionTimer } from './SessionTimer';
import { SettingsPanel } from './SettingsPanel';
import { TechniqueNav } from './TechniqueNav';
import { UsersView } from './UsersView';
import { useBefore, Viewer } from './Viewer';
import { useSession } from '../session';
import { findEntry, isPage, useStore, type Entry } from '../store';

// Brings its own library for formulas, so it is loaded when it is needed.
const ExplainView = lazy(() => import('./explain/ExplainView'));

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
  const hasAccounts = useSession((state) => state.hasAccounts);
  if (view === 'users' && admin) return <main className={`${classes.page} glass`}><UsersView /></main>;
  if (view === 'activity' && admin) {
    return <main className={`${classes.page} glass`}><ActivityView /></main>;
  }
  if (view === 'profile' && hasAccounts) {
    return <main className={`${classes.page} glass`}><ProfileView /></main>;
  }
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

function Content() {
  const status = useStore((state) => state.status);
  const start = useStore((state) => state.start);
  const view = useStore((state) => state.view);
  const presenting = useStore((state) => state.presenting);
  const upload = useStore((state) => state.upload);
  const entry = useStore((state) => findEntry(state.entries, state.selectedId));

  useEffect(() => void start(), [start]);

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
        active={!isPage(view)}
        accept={DROP_TYPES}
        inputProps={{ 'aria-hidden': true }}
        onDrop={(files) => void upload(files)}
        classNames={{ fullScreen: classes.dropPage, root: classes.dropArea }}
      >
        <div className={classes.dropHint} aria-hidden>Drop images to upload them</div>
      </Dropzone.FullScreen>
      <ImageNeeded />
    </div>
  );
}

/** Everything after the login page. */
export default function Application() {
  const hasAccounts = useSession((state) => state.hasAccounts);
  return (
    <>
      <Content />
      {hasAccounts && <SessionTimer />}
    </>
  );
}
