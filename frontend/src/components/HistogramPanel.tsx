import { ActionIcon, SegmentedControl, Tooltip as Hint } from '@mantine/core';
import { IconChevronDown, IconChevronUp } from '@tabler/icons-react';
import { useEffect, useMemo, useState } from 'react';
import {
  Area, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts';
import { getHistogram } from '../api/client';
import { textOf } from '../api/errors';
import type { Channel, Histogram } from '../api/types';
import type { Entry } from '../store';
import { SERIES } from '../theme';
import classes from './HistogramPanel.module.css';
import { Problem } from './Problem';

const RGB: Channel[] = ['red', 'green', 'blue'];
const LEVELS = [0, 64, 128, 192, 255];

type Row = { level: number } & Partial<Record<Channel, number>>;

interface Loaded {
  data: Histogram | null;
  problem: string | null;
}

const NOTHING: Loaded = { data: null, problem: null };

/** ``round`` is another number after somebody asked to try again. */
function useHistogram(id: string | undefined, round: number): Loaded {
  const [loaded, setLoaded] = useState<(Loaded & { id: string }) | null>(null);
  useEffect(() => {
    if (!id) return;
    let current = true;
    setLoaded(null);
    getHistogram(id).then(
      (data) => current && setLoaded({ id, data, problem: null }),
      (reason: unknown) => current && setLoaded({ id, data: null, problem: textOf(reason) }),
    );
    return () => {
      current = false;
    };
  }, [id, round]);
  return loaded && loaded.id === id ? loaded : NOTHING;
}

const total = (values: number[]) => values.reduce((sum, value) => sum + value, 0);

function percent(value: number) {
  if (value === 0) return '0%';
  return value < 0.01 ? '<0.01%' : `${value.toFixed(value < 1 ? 2 : 1)}%`;
}

/** Shares instead of counts, so images of different sizes can be compared. */
function toRows(histogram: Histogram, channels: Channel[]): Row[] {
  const pixels = total(histogram.gray);
  return Array.from({ length: 256 }, (_, level) => {
    const row: Row = { level };
    for (const channel of channels) {
      row[channel] = ((histogram[channel]?.[level] ?? 0) / pixels) * 100;
    }
    return row;
  });
}

/** Scale that keeps the curve readable when a few levels hold most pixels. */
function findScale(rows: Row[], channels: Channel[]) {
  const values = rows.flatMap((row) => channels.map((channel) => row[channel] ?? 0));
  const sorted = values.filter((value) => value > 0).sort((a, b) => b - a);
  const highest = sorted[0] ?? 1;
  const typical = sorted[Math.min(sorted.length - 1, 3 * channels.length)] ?? highest;
  const cut = sorted.length > 24 && highest > typical * 3;
  const wanted = cut ? typical * 1.15 : highest;
  const power = 10 ** Math.floor(Math.log10(wanted));
  const step = [1, 2, 4, 5, 10].map((n) => n * power).find((n) => n >= wanted) ?? wanted;
  return { max: step, cut };
}

interface Curves {
  channels: Channel[];
  rows: Row[];
  scale: { max: number; cut: boolean };
}

function toCurves(histogram: Histogram | null, rgb: boolean): Curves | null {
  if (!histogram) return null;
  const channels: Channel[] = rgb && histogram.red ? RGB : ['gray'];
  const rows = toRows(histogram, channels);
  return { channels, rows, scale: findScale(rows, channels) };
}

/** Use one scale for both charts, unless that would flatten one of them. */
function shareScale(curves: (Curves | null)[]): (Curves | null)[] {
  const scales = curves.map((item) => item?.scale.max ?? 0);
  const highest = Math.max(...scales);
  if (scales.some((max) => max < highest / 2.5)) return curves;
  return curves.map((item) => item && { ...item, scale: { ...item.scale, max: highest } });
}

function ChartTooltip({ active, payload, channels }: {
  active?: boolean;
  payload?: { payload: Row }[];
  channels: Channel[];
}) {
  const row = payload?.[0]?.payload;
  if (!active || !row) return null;
  return (
    <div className={classes.tooltip}>
      <div className="muted">Level {row.level}</div>
      {channels.map((channel) => (
        <div key={channel} className={classes.tooltipRow}>
          <span className={classes.key} style={{ background: SERIES[channel].color }} />
          <strong>{percent(row[channel] ?? 0)}</strong>
          <span className="muted">{SERIES[channel].label}</span>
        </div>
      ))}
    </div>
  );
}

function Chart({ title, entry, curves }: {
  title: string;
  entry: Entry;
  curves: Curves | null;
}) {
  const { mean, std, min, max } = entry.image.statistics;

  return (
    <figure className={classes.chart} aria-label={`Histogram of ${entry.title}`}>
      <figcaption className={classes.caption}>
        <span className={classes.chartTitle}>{title}</span>
        <span className={`${classes.stats} muted tabular`}>
          Mean {mean} &nbsp; Contrast {std} &nbsp; Range {min}–{max}
        </span>
      </figcaption>
      <div className={classes.plot}>
        {curves && (
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={curves.rows} margin={{ top: 6, right: 10, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} stroke="rgb(24 33 29 / 12%)" />
              <XAxis
                dataKey="level" type="number" domain={[0, 255]} ticks={LEVELS}
                tickLine={false} axisLine={{ stroke: 'rgb(24 33 29 / 30%)' }} height={20}
                tick={{ fontSize: 11, fill: '#46524c' }}
              />
              <YAxis
                domain={[0, curves.scale.max]} allowDataOverflow
                ticks={[0, curves.scale.max / 2, curves.scale.max]}
                tickFormatter={(value: number) => `${Number(value.toPrecision(3))}%`}
                tickLine={false} axisLine={false} width={44}
                tick={{ fontSize: 11, fill: '#46524c' }}
              />
              <Tooltip
                content={<ChartTooltip channels={curves.channels} />}
                cursor={{ stroke: '#6b7771', strokeWidth: 1 }}
                isAnimationActive={false}
              />
              {curves.channels.map((channel) =>
                channel === 'gray' ? (
                  <Area
                    key={channel} dataKey={channel} type="linear" dot={false}
                    stroke={SERIES.gray.color} strokeWidth={1.5} fill={SERIES.gray.color}
                    fillOpacity={0.14} isAnimationActive={false} activeDot={{ r: 4 }}
                  />
                ) : (
                  <Line
                    key={channel} dataKey={channel} type="linear" dot={false}
                    stroke={SERIES[channel].color} strokeWidth={1.5}
                    isAnimationActive={false} activeDot={{ r: 4 }}
                  />
                ),
              )}
            </ComposedChart>
          </ResponsiveContainer>
        )}
      </div>
      {curves?.scale.cut && (
        <p className={`${classes.cut} muted`}>The tallest peaks go beyond the scale.</p>
      )}
    </figure>
  );
}

function Table({ columns }: { columns: { title: string; histogram: Histogram | null }[] }) {
  const ranges = Array.from({ length: 16 }, (_, index) => index * 16);
  return (
    <div className={classes.tableScroll} tabIndex={0} role="region" aria-label="Brightness table">
      <table className={`${classes.table} tabular`}>
        <thead>
          <tr>
            <th scope="col">Brightness</th>
            {columns.map((column) => (
              <th key={column.title} scope="col">{column.title}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {ranges.map((start) => (
            <tr key={start}>
              <th scope="row">{start}–{start + 15}</th>
              {columns.map(({ title, histogram }) => (
                <td key={title}>
                  {histogram &&
                    percent(
                      (total(histogram.gray.slice(start, start + 16)) / total(histogram.gray)) * 100,
                    )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

type Display = 'gray' | 'rgb' | 'table';

export function HistogramPanel({ entry, before }: { entry: Entry; before: Entry | null }) {
  const [open, setOpen] = useState(true);
  const [display, setDisplay] = useState<Display>('gray');
  const [round, setRound] = useState(0);
  const { data: after, problem } = useHistogram(entry.image.id, round);
  const { data: earlier, problem: earlierProblem } = useHistogram(before?.image.id, round);
  const failed = problem ?? earlierProblem;

  const hasColor = Boolean(after?.red || earlier?.red);
  const shown = display === 'rgb' && !hasColor ? 'gray' : display;
  // A grayscale image has no RGB curves, so its brightness is drawn instead.
  const someGray = (after && !after.red) || (earlier && !earlier.red);
  const charts = before
    ? [
        { title: 'Before', entry: before, histogram: earlier },
        { title: 'After', entry, histogram: after },
      ]
    : [{ title: 'Original', entry, histogram: after }];
  const rgb = shown === 'rgb';
  const curves = useMemo(() => {
    const own = [toCurves(earlier, rgb), toCurves(after, rgb)];
    return earlier && after ? shareScale(own) : own;
  }, [earlier, after, rgb]);

  return (
    <section className={classes.panel} aria-label="Histogram">
      <div className={classes.header}>
        <h2 className={classes.title}>Histogram</h2>
        {open && shown === 'rgb' && (
          <div className={classes.legend}>
            {(someGray ? [...RGB, 'gray' as const] : RGB).map((channel) => (
              <span key={channel}>
                <span className={classes.key} style={{ background: SERIES[channel].color }} />
                {SERIES[channel].label}
              </span>
            ))}
          </div>
        )}
        <div className={classes.actions}>
          {open && (
            <SegmentedControl
              size="xs"
              aria-label="Histogram display"
              value={shown}
              onChange={(value) => setDisplay(value as Display)}
              data={[
                { value: 'gray', label: 'Brightness' },
                { value: 'rgb', label: 'RGB', disabled: !hasColor },
                { value: 'table', label: 'Table' },
              ]}
            />
          )}
          <Hint label={open ? 'Hide histogram' : 'Show histogram'}>
            <ActionIcon
              aria-label={open ? 'Hide histogram' : 'Show histogram'}
              aria-expanded={open}
              onClick={() => setOpen(!open)}
            >
              {open ? <IconChevronDown size={17} /> : <IconChevronUp size={17} />}
            </ActionIcon>
          </Hint>
        </div>
      </div>
      {open && (
        <div className={classes.body}>
          {failed ? (
            <div className={classes.failed}>
              <Problem centered text={failed} onRetry={() => setRound(round + 1)} />
            </div>
          ) : shown === 'table' ? (
            <Table columns={charts} />
          ) : (
            charts.map(({ title, entry: shownEntry }) => (
              <Chart
                key={title}
                title={title}
                entry={shownEntry}
                curves={curves[title === 'Before' ? 0 : 1]}
              />
            ))
          )}
        </div>
      )}
    </section>
  );
}
