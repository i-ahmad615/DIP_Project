import { memo, type CSSProperties, type MouseEvent } from 'react';
import type { Grid } from '../../api/types';
import { written } from './format';
import classes from './PixelGrid.module.css';

/** From this size on, a number fits into a cell. */
const READABLE = 27;

export interface Box {
  column: number;
  row: number;
  width: number;
  height: number;
}

function colors(value: number, tint: Grid['tint'], strongest: number): CSSProperties {
  if (tint === 'signed') {
    const strength = strongest ? Math.round((Math.abs(value) / strongest) * 42) : 0;
    const hue = value < 0 ? 'var(--mark)' : 'var(--accent)';
    return { background: `color-mix(in srgb, ${hue} ${strength}%, white)` };
  }
  const level = Math.max(0, Math.min(255, value));
  const [r, g, b] =
    tint === 'gray'
      ? [level, level, level]
      : [tint === 'red' ? level : 0, tint === 'green' ? level : 0, tint === 'blue' ? level : 0];
  const light = 0.299 * r + 0.587 * g + 0.114 * b > (tint === 'gray' ? 128 : 105);
  return { background: `rgb(${r} ${g} ${b})`, color: light ? '#000' : '#fff' };
}

interface CellsProps {
  grid: Grid;
  readable: boolean;
  /** Size of the image. Cells beyond it are shown faded. */
  imageSize?: [number, number];
  /** Cells from this one on are still empty. */
  filled: number;
}

const Cells = memo(function Cells({ grid, readable, imageSize, filled }: CellsProps) {
  const { values, tint, left, top } = grid;
  const strongest = tint === 'signed' ? Math.max(...values.flat().map(Math.abs)) : 0;
  const columns = values[0].length;
  return values.flatMap((line, row) =>
    line.map((value, column) => {
      const index = row * columns + column;
      if (index >= filled) return <span key={index} className={classes.blank} />;
      const x = left + column;
      const y = top + row;
      const outside =
        imageSize && (x < 0 || y < 0 || x >= imageSize[0] || y >= imageSize[1]);
      return (
        <span
          key={index}
          className={classes.cell}
          data-outside={outside || undefined}
          style={colors(value, tint, strongest)}
        >
          {readable && written(value)}
        </span>
      );
    }),
  );
});

interface Props {
  grid: Grid;
  cell: number;
  imageSize?: [number, number];
  /** The part that is being used, with a frame around it. */
  frame?: Box;
  /** One cell within the frame that is pointed at. */
  spot?: { column: number; row: number } | null;
  filled?: number;
  /** Shows the image position next to the rows and columns. */
  positions?: boolean;
  onPick?: (column: number, row: number) => void;
  onPoint?: (at: { column: number; row: number } | null) => void;
}

/** Numbers of an image or a kernel, each on the color it stands for. */
export function PixelGrid({
  grid, cell, imageSize, frame, spot, filled = Infinity, positions, onPick, onPoint,
}: Props) {
  const rows = grid.values.length;
  const columns = grid.values[0].length;
  const readable = cell >= READABLE;

  const locate = (event: MouseEvent<HTMLElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    const inside = (value: number, count: number) => Math.min(count - 1, Math.max(0, value));
    return {
      column: inside(Math.floor(((event.clientX - box.left) / box.width) * columns), columns),
      row: inside(Math.floor(((event.clientY - box.top) / box.height) * rows), rows),
    };
  };
  const place = (box: Box): CSSProperties => ({
    width: box.width * cell,
    height: box.height * cell,
    transform: `translate(${box.column * cell}px, ${box.row * cell}px)`,
  });

  return (
    <figure className={classes.figure}>
      <figcaption>
        {grid.label}
        {grid.factor && <span className="muted"> × {grid.factor}</span>}
      </figcaption>
      <div className={classes.frameBox} data-positions={(positions && readable) || undefined}>
        {positions && readable && (
          <>
            <div className={classes.across} style={{ gridTemplateColumns: `repeat(${columns}, ${cell}px)` }}>
              {grid.values[0].map((_, column) => (
                <span key={column}>{written(grid.left + column)}</span>
              ))}
            </div>
            <div className={classes.down} style={{ gridTemplateRows: `repeat(${rows}, ${cell}px)` }}>
              {grid.values.map((_, row) => (
                <span key={row}>{written(grid.top + row)}</span>
              ))}
            </div>
          </>
        )}
        <div
          className={classes.grid}
          data-pick={onPick !== undefined || undefined}
          style={{
            gridTemplateColumns: `repeat(${columns}, ${cell}px)`,
            gridAutoRows: cell,
            fontSize: Math.min(17, cell * 0.24 + 4),
          }}
          onClick={onPick && ((event) => {
            const { column, row } = locate(event);
            onPick(column, row);
          })}
          onMouseMove={onPoint && ((event) => onPoint(locate(event)))}
          onMouseLeave={onPoint && (() => onPoint(null))}
        >
          <Cells grid={grid} readable={readable} imageSize={imageSize} filled={filled} />
          {frame && <div className={classes.window} style={place(frame)} />}
          {spot && <div className={classes.spot} style={place({ ...spot, width: 1, height: 1 })} />}
        </div>
      </div>
    </figure>
  );
}
