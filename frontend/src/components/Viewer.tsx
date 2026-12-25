import { ActionIcon, Button, SegmentedControl, Tabs, Tooltip } from '@mantine/core';
import {
  IconArrowForwardUp, IconGridDots, IconLayoutGridAdd, IconLayoutGridRemove,
} from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { ReactCompareSlider } from 'react-compare-slider';
import { findEntry, findOriginal, useStore, type Entry } from '../store';
import { ImagePane } from './ImagePane';
import { useZoom } from './useZoom';
import classes from './Viewer.module.css';
import { ZoomButtons } from './ZoomButtons';

type Mode = 'slider' | 'side' | 'single';

const MODES = [
  { value: 'slider', label: 'Slider' },
  { value: 'side', label: 'Side by side' },
  { value: 'single', label: 'Result only' },
];

const ratio = ({ image }: Entry) => image.width / image.height;

/** The image a result is compared with: the step before it, or the upload. */
export function useBefore(): {
  before: Entry | null;
  hasSteps: boolean;
  from: 'input' | 'original';
  setFrom: (from: 'input' | 'original') => void;
} {
  const entries = useStore((state) => state.entries);
  const selectedId = useStore((state) => state.selectedId);
  const [from, setFrom] = useState<'input' | 'original'>('input');

  const entry = findEntry(entries, selectedId);
  const input = entry?.origin ? findEntry(entries, entry.origin.inputId) : null;
  const original = entry?.origin ? findOriginal(entries, entry) : null;
  const hasSteps = input !== null && original !== null && input !== original;
  const before = hasSteps && from === 'original' ? original : (input ?? original);
  return { before, hasSteps, from, setFrom };
}

interface Props {
  entry: Entry;
  comparison: ReturnType<typeof useBefore>;
}

export function Viewer({ entry, comparison }: Props) {
  const { before, hasSteps, from, setFrom } = comparison;
  const entries = useStore((state) => state.entries);
  const operations = useStore((state) => state.operations);
  const select = useStore((state) => state.select);
  const setInput = useStore((state) => state.setInput);
  const setView = useStore((state) => state.setView);
  const isInput = useStore((state) => state.inputId === entry.image.id);
  const compared = useStore((state) => state.compareIds.includes(entry.image.id));
  const toggleCompare = useStore((state) => state.toggleCompare);

  const operationId = entry.origin?.operationId;
  const operation = operations.find((item) => item.id === operationId);
  const outputs = entry.origin
    ? entries.filter((other) => other.origin?.runId === entry.origin?.runId)
    : [];

  const [mode, setMode] = useState<Mode>('slider');
  const preferred = operation?.view ?? 'slider';
  useEffect(() => setMode(preferred), [preferred, operationId]);

  // The slider lays one image over the other, so both need the same shape.
  const sameShape = before !== null && Math.abs(ratio(before) / ratio(entry) - 1) < 0.02;
  const shownMode: Mode = !before ? 'single' : mode === 'slider' && !sameShape ? 'side' : mode;

  const zoom = useZoom(entry.origin ? (before?.image.id ?? entry.image.id) : entry.image.id);

  return (
    <section className={classes.viewer} aria-label="Image viewer">
      <div className={classes.toolbar}>
        <div className={classes.heading}>
          <h2 className={classes.title}>{operation?.name ?? entry.title}</h2>
          <p className={classes.detail} title={entry.detail}>
            {entry.detail || 'No settings'}
          </p>
        </div>
        <div className={classes.controls}>
          {hasSteps && (
            <SegmentedControl
              size="xs"
              aria-label="Compare with"
              value={from}
              onChange={(value) => setFrom(value as typeof from)}
              data={[
                { value: 'input', label: 'Previous step' },
                { value: 'original', label: 'Original' },
              ]}
            />
          )}
          {before && (
            <SegmentedControl
              size="xs"
              aria-label="Comparison layout"
              value={shownMode}
              onChange={(value) => setMode(value as Mode)}
              data={MODES.map((item) => ({
                ...item,
                disabled: item.value === 'slider' && !sameShape,
              }))}
            />
          )}
          <ZoomButtons zoom={zoom} />
          <Tooltip label={compared ? 'Remove from Compare' : 'Add to Compare'}>
            <ActionIcon
              aria-label={compared ? 'Remove from Compare' : 'Add to Compare'}
              aria-pressed={compared}
              variant={compared ? 'light' : 'subtle'}
              color={compared ? 'accent' : 'gray'}
              onClick={() => toggleCompare(entry.image.id)}
            >
              {compared ? <IconLayoutGridRemove size={17} /> : <IconLayoutGridAdd size={17} />}
            </ActionIcon>
          </Tooltip>
          {entry.origin && (
            <Tooltip label="See how single pixels were calculated">
              <Button
                size="compact-sm"
                variant="default"
                leftSection={<IconGridDots size={15} />}
                onClick={() => {
                  // Also brings back the settings that made this result.
                  select(entry.image.id);
                  setView('explain');
                }}
              >
                How it works
              </Button>
            </Tooltip>
          )}
          {entry.origin && (
            <Tooltip label="Apply the next technique to this result">
              <Button
                size="compact-sm"
                variant="default"
                leftSection={<IconArrowForwardUp size={15} />}
                disabled={isInput}
                onClick={() => setInput(entry.image.id)}
              >
                {isInput ? 'In use as input' : 'Use as input'}
              </Button>
            </Tooltip>
          )}
        </div>
      </div>

      {outputs.length > 1 && (
        <Tabs
          value={entry.image.id}
          onChange={(id) => id && select(id)}
          classNames={{ list: classes.outputs, tab: classes.output }}
        >
          <Tabs.List>
            {outputs.map((output) => (
              <Tabs.Tab key={output.image.id} value={output.image.id}>
                {output.title}
              </Tabs.Tab>
            ))}
          </Tabs.List>
        </Tabs>
      )}

      <div className={classes.stage}>
        {shownMode === 'single' && <ImagePane entry={entry} zoom={zoom} />}
        {shownMode === 'side' && before && (
          <div className={classes.side}>
            <ImagePane entry={before} zoom={zoom} label={`Before: ${before.title}`} />
            <ImagePane entry={entry} zoom={zoom} label={`After: ${entry.title}`} />
          </div>
        )}
        {shownMode === 'slider' && before && (
          <ReactCompareSlider
            className={classes.slider}
            onlyHandleDraggable={zoom.scale > 1}
            itemOne={<ImagePane entry={before} zoom={zoom} label={`Before: ${before.title}`} />}
            itemTwo={
              <ImagePane
                entry={entry}
                zoom={zoom}
                label={`After: ${entry.title}`}
                labelSide="right"
              />
            }
          />
        )}
      </div>
    </section>
  );
}
