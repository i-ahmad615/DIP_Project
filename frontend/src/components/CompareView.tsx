import { ActionIcon, Button, Tooltip } from '@mantine/core';
import { IconX } from '@tabler/icons-react';
import { findEntry, MAX_COMPARE, useStore, type Entry } from '../store';
import classes from './CompareView.module.css';
import { ImagePane } from './ImagePane';
import { SaveButton } from './SaveButton';
import { useZoom } from './useZoom';
import { ZoomButtons } from './ZoomButtons';

export function CompareView() {
  const entries = useStore((state) => state.entries);
  const compareIds = useStore((state) => state.compareIds);
  const operations = useStore((state) => state.operations);
  const toggleCompare = useStore((state) => state.toggleCompare);
  const setView = useStore((state) => state.setView);
  const zoom = useZoom('compare');
  const shown = compareIds
    .map((id) => findEntry(entries, id))
    .filter((entry): entry is Entry => entry !== null);

  if (shown.length === 0) {
    return (
      <div className={`panel ${classes.empty}`}>
        <h2>Compare results side by side</h2>
        <p className="muted">
          Click two to {MAX_COMPARE} images in the history below. They zoom and move together,
          so you can check the same spot in each one.
        </p>
        {entries.length < 2 && (
          <Button variant="default" onClick={() => setView('workspace')}>
            Go to Workspace to create results
          </Button>
        )}
      </div>
    );
  }

  return (
    <section className={classes.view} aria-label="Compare">
      <div className={classes.header}>
        <span className="muted">
          {shown.length} of {MAX_COMPARE} images. Zoom and position are linked.
        </span>
        <ZoomButtons zoom={zoom} />
      </div>
      <div className={classes.grid} data-count={shown.length}>
        {shown.map((entry) => {
          const { image, origin } = entry;
          const operation = operations.find((item) => item.id === origin?.operationId);
          const input = origin && findEntry(entries, origin.inputId);
          return (
            <article key={image.id} className={`panel ${classes.tile}`}>
              <header className={classes.tileHeader}>
                <div className={classes.text}>
                  <h2 className="truncate">{entry.title}</h2>
                  <p className="truncate muted" title={entry.detail}>
                    {operation
                      ? [input && `From ${input.title}`, entry.detail].filter(Boolean).join(', ')
                      : 'Original'}
                  </p>
                </div>
                <SaveButton entry={entry} compact />
                <Tooltip label="Remove from Compare">
                  <ActionIcon
                    aria-label={`Remove ${entry.title} from Compare`}
                    onClick={() => toggleCompare(image.id)}
                  >
                    <IconX size={16} />
                  </ActionIcon>
                </Tooltip>
              </header>
              <div className={classes.stage}>
                <ImagePane entry={entry} zoom={zoom} />
              </div>
              <footer className={`${classes.footer} muted tabular`}>
                <span>{image.width} × {image.height} px</span>
                <span>{image.color_mode}</span>
                <span>Mean {image.statistics.mean}</span>
                <span>Contrast {image.statistics.std}</span>
              </footer>
            </article>
          );
        })}
      </div>
    </section>
  );
}
