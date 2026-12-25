import { ActionIcon, Button, Loader, SegmentedControl, Tooltip } from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import {
  IconChevronLeft, IconChevronRight, IconPlayerPauseFilled, IconPlayerPlayFilled,
  IconPresentation, IconPresentationOff,
} from '@tabler/icons-react';
import { useEffect, useState, type KeyboardEvent } from 'react';
import { PREVIEW_SIZE } from '../../api/client';
import type { ColorChannel, ProcessRequest } from '../../api/types';
import {
  currentOperation, currentParams, findEntry, needsSecond, secondImage, useStore, type Entry,
} from '../../store';
import { Problem } from '../Problem';
import { ServerImage } from '../ServerImage';
import { SettingsPanel } from '../SettingsPanel';
import { TechniqueNav, TechniqueSelect } from '../TechniqueNav';
import { Calculation } from './Calculation';
import classes from './ExplainView.module.css';
import { Formula } from './Formula';
import { PlacePicker } from './PlacePicker';
import { useExplanation } from './useExplanation';
import { usePresenting } from './usePresenting';

const PLAY_EVERY_MS = 750;

const CHANNELS = [
  { value: 'red', label: 'Red' },
  { value: 'green', label: 'Green' },
  { value: 'blue', label: 'Blue' },
];

const MOVES: Record<string, [number, number]> = {
  ArrowLeft: [-1, 0],
  ArrowRight: [1, 0],
  ArrowUp: [0, -1],
  ArrowDown: [0, 1],
};

/** What to explain: the chosen technique with its settings on the chosen input. */
function useTask(): string | null {
  return useStore((state) => {
    const operation = currentOperation(state);
    if (!operation || !state.inputId) return null;
    const params = currentParams(state);
    const second = needsSecond(operation, params) ? secondImage(state) : null;
    if (needsSecond(operation, params) && !second) return null;
    const task: ProcessRequest = {
      operation: operation.id,
      image_id: state.inputId,
      second_image_id: second,
      params,
    };
    return JSON.stringify(task);
  });
}

/** Sizes such as 3 × 3 stay on one line. */
const keepTogether = (text: string) => text.replace(/(\d) × (\d)/g, '$1\u00a0×\u00a0$2');

function Picture({ entry, className }: { entry: Entry; className: string }) {
  return (
    <ServerImage
      className={className}
      imageId={entry.image.id}
      size={PREVIEW_SIZE}
      alt={entry.title}
      draggable={false}
    />
  );
}

/** Shows how a technique works out single pixels, for use in class. */
export default function ExplainView() {
  // A slider sends many values, so wait until it rests.
  const [task] = useDebouncedValue(useTask(), 160);
  const [channel, setChannel] = useState<ColorChannel>('red');
  const { shown, picture, active, setActive, loading, problem, load } = useExplanation(task, channel);
  const entries = useStore((state) => state.entries);
  const { presenting, canPresent, toggle } = usePresenting();

  const [playing, setPlaying] = useState(false);
  /** While true, results after the current pixel are still hidden. */
  const [building, setBuilding] = useState(false);
  const figure = shown?.figure ?? null;
  const count = figure?.cells.length ?? 0;

  useEffect(() => {
    if (!playing) return;
    if (active >= count - 1) {
      setPlaying(false);
      setBuilding(false);
      return;
    }
    const timer = setTimeout(() => setActive(active + 1), PLAY_EVERY_MS);
    return () => clearTimeout(timer);
  }, [playing, active, count, setActive]);

  // Another technique, setting, or place starts over.
  useEffect(() => {
    setPlaying(false);
    setBuilding(false);
  }, [figure]);

  function togglePlaying() {
    if (!playing && (!building || active >= count - 1)) {
      setActive(0);
      setBuilding(true);
    }
    setPlaying(!playing);
  }

  function show(index: number) {
    setPlaying(false);
    setActive(index);
  }

  const columns = figure?.output.values[0].length ?? 1;
  const x = figure ? figure.output.left + (active % columns) : 0;
  const y = figure ? figure.output.top + Math.floor(active / columns) : 0;

  function move(event: KeyboardEvent) {
    const step = MOVES[event.key];
    if (!step || !figure || (event.target as HTMLElement).closest('input')) return;
    event.preventDefault();
    const [nextX, nextY] = [x + step[0], y + step[1]];
    const [width, height] = figure.result_size;
    if (nextX < 0 || nextY < 0 || nextX >= width || nextY >= height) return;
    const column = nextX - figure.output.left;
    const row = nextY - figure.output.top;
    if (column >= 0 && row >= 0 && column < columns && row < figure.output.values.length) {
      show(row * columns + column);
    } else {
      void load({ x: nextX, y: nextY, onResult: true });
    }
  }

  const input = shown && findEntry(entries, shown.task.image_id);
  const second = shown && findEntry(entries, shown.task.second_image_id);

  /** The block of the figure, seen in an image of another size. */
  const blockIn = (width: number, height: number) => {
    const source = figure!.sources[0];
    const cell = figure!.cells[Math.floor(count / 2)];
    const at = cell.source ?? source;
    const [scaleX, scaleY] = [width / figure!.input_size[0], height / figure!.input_size[1]];
    return {
      x: at.left * scaleX,
      y: at.top * scaleY,
      width: at.values[0].length * scaleX,
      height: at.values.length * scaleY,
    };
  };

  return (
    <main className={`${classes.view} glass`} data-presenting={presenting || undefined}>
      {!presenting && <TechniqueNav />}
      <div
        className={classes.center}
        role="group"
        aria-label="Calculation"
        tabIndex={0}
        onKeyDown={move}
      >
        {!presenting && <TechniqueSelect className={classes.technique} />}
        <div className={classes.toolbar}>
          <Tooltip label="Work through this part of the image, pixel by pixel">
            <Button
              variant={playing ? 'default' : 'filled'}
              disabled={!figure}
              leftSection={
                playing ? <IconPlayerPauseFilled size={15} /> : <IconPlayerPlayFilled size={15} />
              }
              onClick={togglePlaying}
            >
              {playing ? 'Pause' : 'Play'}
            </Button>
          </Tooltip>
          <ActionIcon
            size={36}
            variant="default"
            aria-label="Previous pixel"
            disabled={!figure || active <= 0}
            onClick={() => show(active - 1)}
          >
            <IconChevronLeft size={18} />
          </ActionIcon>
          <ActionIcon
            size={36}
            variant="default"
            aria-label="Next pixel"
            disabled={active >= count - 1}
            onClick={() => show(active + 1)}
          >
            <IconChevronRight size={18} />
          </ActionIcon>
          {figure && (
            <p className={`${classes.place} tabular`}>
              Result pixel <strong>({x}, {y})</strong>
            </p>
          )}
          {loading && <Loader size={18} className={classes.busy} aria-label="Calculating" />}
          <div className={classes.right}>
            {figure?.by_channel && (
              <SegmentedControl
                size="xs"
                aria-label="Color channel"
                value={channel}
                onChange={(value) => setChannel(value as ColorChannel)}
                data={CHANNELS}
              />
            )}
            {canPresent && (
              <Button
                variant="default"
                leftSection={
                  presenting ? <IconPresentationOff size={17} /> : <IconPresentation size={17} />
                }
                onClick={toggle}
              >
                {presenting ? 'Stop presenting' : 'Present'}
              </Button>
            )}
          </div>
        </div>

        {figure && input ? (
          <>
            <div className={classes.images}>
              <PlacePicker
                title={second ? 'First image' : 'Input'}
                width={input.image.width}
                height={input.image.height}
                block={blockIn(input.image.width, input.image.height)}
                onPick={(px, py) => void load({ x: px, y: py, onResult: false })}
              >
                {(className) => <Picture entry={input} className={className} />}
              </PlacePicker>
              {second && (
                <PlacePicker
                  title="Second image"
                  width={second.image.width}
                  height={second.image.height}
                  block={blockIn(second.image.width, second.image.height)}
                  onPick={(px, py) =>
                    void load({
                      x: Math.floor((px * input.image.width) / second.image.width),
                      y: Math.floor((py * input.image.height) / second.image.height),
                      onResult: false,
                    })
                  }
                >
                  {(className) => <Picture entry={second} className={className} />}
                </PlacePicker>
              )}
              <PlacePicker
                title="Result"
                width={figure.result_size[0]}
                height={figure.result_size[1]}
                block={{
                  x: figure.output.left,
                  y: figure.output.top,
                  width: columns,
                  height: figure.output.values.length,
                }}
                onPick={(px, py) => void load({ x: px, y: py, onResult: true })}
              >
                {(className) =>
                  picture && (
                    <img className={className} src={picture} alt="Result" draggable={false} />
                  )
                }
              </PlacePicker>
            </div>
            <p className={classes.hint}>
              Click or tap any place in an image. The arrow keys move by one pixel.
            </p>
            <Calculation
              figure={figure}
              active={active}
              filled={building ? active + 1 : Infinity}
              onPick={show}
            />
          </>
        ) : (
          <div className={classes.empty}>
            {problem && <Problem centered text={problem.text} onRetry={problem.retry} />}
            {!problem && task && <Loader aria-label="Calculating" />}
            {!task && 'This technique needs a second image. Choose or upload one in the settings.'}
          </div>
        )}
      </div>
      <aside className={classes.side}>
        {presenting && <TechniqueSelect className={classes.technique} />}
        <SettingsPanel live>
          {figure && (
            <div className={classes.method}>
              <Formula className={classes.formula}>{figure.formula}</Formula>
              <ol>
                {figure.how.map((step) => <li key={step}>{keepTogether(step)}</li>)}
              </ol>
            </div>
          )}
        </SettingsPanel>
      </aside>
    </main>
  );
}
