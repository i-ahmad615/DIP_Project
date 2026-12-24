import { Button, Loader, SegmentedControl } from '@mantine/core';
import { Dropzone } from '@mantine/dropzone';
import { useEffect } from 'react';
import classes from './App.module.css';
import { CompareView } from './components/CompareView';
import { DROP_TYPES, EmptyState } from './components/EmptyState';
import { HistogramPanel } from './components/HistogramPanel';
import { HistoryStrip } from './components/HistoryStrip';
import { InfoPanel } from './components/InfoPanel';
import { SaveButton } from './components/SaveButton';
import { SettingsPanel } from './components/SettingsPanel';
import { TechniqueNav } from './components/TechniqueNav';
import { UploadButton } from './components/UploadButton';
import { useBefore, Viewer } from './components/Viewer';
import { findEntry, useStore, type Entry } from './store';

function Header({ entry }: { entry: Entry | null }) {
  const view = useStore((state) => state.view);
  const setView = useStore((state) => state.setView);
  const compareCount = useStore((state) => state.compareIds.length);

  return (
    <header className={classes.header}>
      <img src="/icon.svg" alt="" width={28} height={28} />
      <h1 className={classes.name}>Image Enhancement and Analysis</h1>
      {entry && (
        <>
          <SegmentedControl
            className={classes.views}
            aria-label="View"
            value={view}
            onChange={(value) => setView(value as typeof view)}
            data={[
              { value: 'workspace', label: 'Workspace' },
              { value: 'compare', label: compareCount ? `Compare (${compareCount})` : 'Compare' },
            ]}
          />
          <div className={classes.actions}>
            <UploadButton variant="default" />
            {view === 'workspace' && <SaveButton entry={entry} />}
          </div>
        </>
      )}
    </header>
  );
}

function Workspace({ entry }: { entry: Entry }) {
  const comparison = useBefore();
  return (
    <main className={classes.workspace}>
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

export function App() {
  const status = useStore((state) => state.status);
  const start = useStore((state) => state.start);
  const view = useStore((state) => state.view);
  const upload = useStore((state) => state.upload);
  const entry = useStore((state) => findEntry(state.entries, state.selectedId));

  useEffect(() => void start(), [start]);

  if (status === 'offline') {
    return (
      <div className={classes.message}>
        <h1>The server is not responding</h1>
        <p className="muted">
          Try again in a moment. If the application runs on your own computer, start it
          with <code>python run.py</code> in the project folder.
        </p>
        <Button onClick={() => void start()}>Try again</Button>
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
      <Header entry={entry} />
      {!entry && <main className={classes.start}><EmptyState /></main>}
      {entry && view === 'workspace' && <Workspace entry={entry} />}
      {entry && view === 'compare' && <main className={classes.compare}><CompareView /></main>}
      {entry && <HistoryStrip />}
      <Dropzone.FullScreen
        active={entry !== null}
        accept={DROP_TYPES}
        onDrop={(files) => void upload(files)}
      >
        <div className={classes.dropHint}>Drop images to upload them</div>
      </Dropzone.FullScreen>
    </div>
  );
}
