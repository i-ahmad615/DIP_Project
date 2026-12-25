import { useViewportSize } from '@mantine/hooks';
import { useEffect, useState } from 'react';
import type { Figure } from '../../api/types';
import { useSize } from '../useZoom';
import classes from './Calculation.module.css';
import { CurveChart } from './CurveChart';
import { product, signed, written } from './format';
import { PixelGrid } from './PixelGrid';

/** Numbers no longer fit into cells that are smaller than this. */
const READABLE_CELL = 27;
const LARGEST_CELL = 52;
/** Height of everything in this view besides the images and the grids. */
const USED_HEIGHT = 345;
/** Space for a sign between two grids, and for the positions beside a grid. */
const SIGN = 36;
const POSITIONS = 34;
/** Below this width, the grids go under each other. */
const NARROW = 620;

interface Props {
  figure: Figure;
  active: number;
  /** How many results have been worked out so far. */
  filled: number;
  onPick: (index: number) => void;
}

/** From the input values to the result, with the real numbers. */
export function Calculation({ figure, active, filled, onPick }: Props) {
  const { ref, size } = useSize<HTMLDivElement>();
  const screen = useViewportSize();
  const [spot, setSpot] = useState<{ column: number; row: number } | null>(null);
  useEffect(() => setSpot(null), [active, figure]);

  const { output, curve, input_size: inputSize } = figure;
  const cell = figure.cells[active] ?? figure.cells[0];
  const sources = cell.source ? [cell.source] : figure.sources;
  const kernels = cell.weights ? [cell.weights] : figure.kernels;
  const [column, row, width, height] = cell.window;
  const outputColumns = output.values[0].length;

  // Kernels stand above each other, so only the widest one counts.
  const narrow = size.width < NARROW;
  const sourceColumns = sources.reduce((sum, grid) => sum + grid.values[0].length, 0);
  const kernelColumns = kernels[0]?.values[0].length ?? 0;
  const chartSize = narrow ? Math.min(280, size.width) : Math.min(290, size.width * 0.36);
  const signs = sources.length + (kernels.length > 0 ? 1 : 0) + (curve ? 1 : 0);
  // Only the first input and the result show positions.
  const fixed = signs * SIGN + 2 * POSITIONS + (curve ? chartSize : 0);
  // The grids and the lines below them should fit under the images without scrolling.
  const rows = Math.max(...[...sources, output].map((grid) => grid.values.length));
  const largest = Math.max(
    READABLE_CELL,
    Math.min(
      narrow ? 40 : LARGEST_CELL,
      Math.floor((screen.height * 0.73 - USED_HEIGHT) / rows),
    ),
  );
  const fit = (space: number, columns: number) =>
    Math.max(4, Math.min(largest, Math.floor(space / columns)));
  const usedColumns = sourceColumns + kernelColumns;
  const common = fit(size.width - fixed, usedColumns + outputColumns);
  // A large window gets small cells without numbers, but the result stays readable.
  const outputCell = narrow
    ? fit(size.width - POSITIONS, outputColumns)
    : Math.max(common, READABLE_CELL);
  const sourceCell = narrow
    ? fit(size.width - POSITIONS, sources[0].values[0].length)
    : fit(size.width - fixed - outputCell * outputColumns, usedColumns);
  const kernelCell = kernels.length > 1 ? Math.min(sourceCell, 40) : sourceCell;

  const point = (at: { column: number; row: number } | null) => {
    const inside =
      at && at.column >= column && at.row >= row && at.column < column + width && at.row < row + height;
    setSpot(inside ? { column: at.column - column, row: at.row - row } : null);
  };
  const hasPairs = kernels.length > 0;
  /** Without a further step, such as subtracting the filtered value from the pixel. */
  const isSum = figure.join !== '' || (hasPairs && (output.label === 'Result' || cell.weights !== null));
  const value = spot && sources[0].values[row + spot.row]?.[column + spot.column];
  const outside = sources.some(
    ({ left, top, values }) =>
      left < 0 || top < 0 ||
      left + values[0].length > inputSize[0] || top + values.length > inputSize[1],
  );

  return (
    <div ref={ref} className={classes.calculation}>
      {size.width > 0 && (
        <div className={classes.row} data-narrow={narrow || undefined}>
          {sources.map((source, index) => (
            <div key={source.label} className={classes.part}>
              {index > 0 && <span className={classes.sign}>{figure.join}</span>}
              <PixelGrid
                grid={source}
                cell={sourceCell}
                imageSize={inputSize}
                frame={{ column, row, width, height }}
                spot={spot && { column: column + spot.column, row: row + spot.row }}
                onPoint={hasPairs ? point : undefined}
                positions={index === 0}
              />
            </div>
          ))}
          {kernels.length > 0 && (
            <div className={classes.part}>
              <span className={classes.sign}>×</span>
              <div className={classes.kernels}>
                {kernels.map((kernel) => (
                  <PixelGrid
                    key={kernel.label}
                    grid={kernel}
                    cell={kernelCell}
                    spot={spot}
                    onPoint={setSpot}
                  />
                ))}
              </div>
            </div>
          )}
          {curve && (
            <div className={classes.part}>
              <span className={classes.sign}>→</span>
              <CurveChart curve={curve} level={sources[0].values[row][column]} size={chartSize} />
            </div>
          )}
          <div className={classes.part}>
            <span className={classes.sign}>{isSum ? '=' : '→'}</span>
            <PixelGrid
              grid={output}
              cell={outputCell}
              frame={{
                column: active % outputColumns,
                row: Math.floor(active / outputColumns),
                width: 1,
                height: 1,
              }}
              filled={filled}
              onPick={(at, line) => onPick(line * outputColumns + at)}
              positions
            />
          </div>
        </div>
      )}
      <div className={classes.lines} aria-live="polite">
        {cell.lines.map((line) => <p key={line}>{line}</p>)}
      </div>
      {hasPairs && (
        <p className={`${classes.pair} tabular`}>
          {spot && value !== null && value !== undefined
            ? kernels
                .map(({ values, factor }) => {
                  const weight = values[spot.row][spot.column];
                  return `${written(value)} × ${signed(weight)} = ${product(value, weight)}${
                    factor ? `, then × ${factor}` : ''
                  }`;
                })
                .join('  and  ')
            : 'Point at a number in the red frame to see what it is multiplied by.'}
        </p>
      )}
      {outside && (
        <p className={classes.pair}>
          Faded values lie outside the image. They are filled in from the pixels at its edge.
        </p>
      )}
    </div>
  );
}
