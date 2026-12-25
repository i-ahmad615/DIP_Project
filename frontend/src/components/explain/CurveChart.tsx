import type { Curve } from '../../api/types';
import { SERIES } from '../../theme';
import classes from './CurveChart.module.css';

const TICKS = [0, 64, 128, 192, 255];

interface Props {
  curve: Curve;
  /** The input level of the pixel that is being explained. */
  level: number;
  size: number;
}

/** Output level for every input level, with the way one pixel takes through it. */
export function CurveChart({ curve, level, size }: Props) {
  const { values, marks, histogram } = curve;
  const output = values[level];
  const highest = histogram ? Math.max(...histogram) : 1;
  // Levels are drawn in the middle of their column, on a field of 256 by 256.
  const x = (value: number) => value + 0.5;
  const y = (value: number) => 255.5 - value;
  const line = values.map((value, index) => `${x(index)},${y(value)}`).join(' ');

  return (
    <figure className={classes.figure}>
      <figcaption>Output for every input level</figcaption>
      <svg
        viewBox="-36 -8 300 300"
        width={size}
        height={size}
        role="img"
        aria-label={`Input level ${level} becomes output level ${output}`}
      >
        {TICKS.map((tick) => (
          <g key={tick} className={classes.axis}>
            <line x1={0} x2={256} y1={y(tick)} y2={y(tick)} />
            <text x={-7} y={y(tick) + 4} textAnchor="end">{tick}</text>
            <text x={x(tick)} y={271} textAnchor="middle">{tick}</text>
          </g>
        ))}
        <text x={128} y={288} textAnchor="middle" className={classes.name}>Input level</text>
        {histogram?.map(
          (count, index) =>
            count > 0 && (
              <rect
                key={index}
                x={index}
                y={256 - (count / highest) * 200}
                width={1}
                height={(count / highest) * 200}
                className={classes.bar}
              />
            ),
        )}
        {marks.map((mark) => (
          <line key={mark} x1={x(mark)} x2={x(mark)} y1={0} y2={256} className={classes.mark} />
        ))}
        <polyline points={line} className={classes.curve} stroke={SERIES.gray.color} />
        <polyline
          points={`${x(level)},256 ${x(level)},${y(output)} 0,${y(output)}`}
          className={classes.path}
        />
        <circle cx={x(level)} cy={y(output)} r={5} className={classes.point} />
      </svg>
    </figure>
  );
}
