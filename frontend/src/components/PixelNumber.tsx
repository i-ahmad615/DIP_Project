import classes from './PixelNumber.module.css';

/** "404" in large pixels. Some of them are wrong, like salt-and-pepper noise in a photo. */
const ROWS = [
  '#..#..###..#..#',
  '#..#.#...#.#..#',
  '#..#.#...#.#..#',
  '####.#...#.####',
  '...#.#...#....#',
  '...#.#...#....#',
  '...#..###.....#',
];
const NOISE = ['3,5', '1,6', '9,2', '12,6', '-1,1', '10,-1', '14,3'];
const EDGE = 1;
const SIZE = 10;

const width = ROWS[0].length + 2 * EDGE;
const height = ROWS.length + 2 * EDGE;
const cells = Array.from({ length: width * height }, (_, index) => {
  const x = index % width;
  const y = Math.floor(index / width);
  const place = `${x - EDGE},${y - EDGE}`;
  const isSet = ROWS[y - EDGE]?.[x - EDGE] === '#';
  return { x, y, isLit: isSet !== NOISE.includes(place) };
});

export function PixelNumber() {
  return (
    <svg
      className={classes.picture}
      viewBox={`0 0 ${width * SIZE} ${height * SIZE}`}
      role="img"
      aria-label="404"
    >
      {cells.map(({ x, y, isLit }) => (
        <rect
          key={`${x},${y}`}
          x={x * SIZE + 0.5}
          y={y * SIZE + 0.5}
          width={SIZE - 1}
          height={SIZE - 1}
          data-lit={isLit || undefined}
        />
      ))}
    </svg>
  );
}
