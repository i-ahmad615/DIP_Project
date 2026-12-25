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
import { Maintenance } from './Maintenance';
import { MaintenanceBar } from './MaintenanceControls';
import { PageNotAllowed, PageNotFound } from './NotFound';
import { ProfileView } from './ProfileView';
import { SessionTimer } from './SessionTimer';
import { SettingsPanel } from './SettingsPanel';
import { TechniqueNav } from './TechniqueNav';
import { UsersView } from './UsersView';
import { useBefore, Viewer } from './Viewer';
import { openPage, useAddress } from '../address';
import { useClosed, useSession } from '../session';
import { findEntry, needsImage, useStore, worksWithImages, type Entry } from '../store';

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
  const page = useAddress((state) => state.page);
  const admin = useSession((state) => state.admin);
  const hasAccounts = useSession((state) => state.hasAccounts);
  const content = { about: AboutView, users: UsersView, activity: ActivityView, profile: ProfileView };
  if (page === null || (page === 'profile' && !hasAccounts)) return <PageNotFound />;
  if ((page === 'users' || page === 'activity') && !admin) return <PageNotAllowed />;
  if (page in content) {
    const Content = content[page as keyof typeof content];
    // With a key, each page starts at its top.
    return <main key={page} className={`${classes.page} glass`}><Content /></main>;
  }
  if (!entry) {
    return <main className={`${classes.page} glass`} data-centered><EmptyState /></main>;
  }
  if (page === 'compare') return <main className={`${classes.compare} glass`}><CompareView /></main>;
  if (page !== 'explain') return <Workspace entry={entry} />;
  return (
    <Suspense fallback={<div className={classes.waiting}><Loader aria-label="Loading" /></div>}>
      <ExplainView />
    </Suspense>
  );
}

function Content() {
  const status = useStore((state) => state.status);
  const start = useStore((state) => state.start);
  const setWanted = useStore((state) => state.setWanted);
  const page = useAddress((state) => state.page);
  const closed = useClosed();
  const presenting = useStore((state) => state.presenting);
  const upload = useStore((state) => state.upload);
  const entry = useStore((state) => findEntry(state.entries, state.selectedId));

  // Again after the maintenance, because nothing could be loaded during it.
  useEffect(() => {
    if (!closed) void start();
  }, [start, closed]);

  // Somebody can open the address of a page that has nothing to show yet.
  const lacksImage = status === 'ready' && entry === null && needsImage(page);
  useEffect(() => {
    if (!lacksImage || !needsImage(page)) return;
    openPage('workspace', { replace: true });
    setWanted(page);
  }, [lacksImage, page, setWanted]);

  if (closed) return <Maintenance />;

  if (status === 'offline') {
    return (
      <div className={classes.message}>
        <main className={`${classes.notice} glass`}>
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
      {!presenting && <MaintenanceBar />}
      <View entry={entry} />
      {entry && (page === 'workspace' || page === 'compare') && <HistoryStrip />}
      <Dropzone.FullScreen
        active={worksWithImages(page)}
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
