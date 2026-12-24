import type { ImageInfo } from '../api/types';
import type { Entry } from '../store';
import classes from './InfoPanel.module.css';

function fileSize(bytes: number) {
  return bytes < 1024 * 1024
    ? `${Math.max(1, Math.round(bytes / 1024))} KB`
    : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

const CHANNELS: Record<number, string> = { 1: '1', 2: '2 (gray, alpha)', 3: '3 (RGB)', 4: '4 (RGB, alpha)' };

/** Contrast is the standard deviation of the brightness. */
const ROWS: [string, (image: ImageInfo) => string | null][] = [
  ['Dimensions (px)', (image) => `${image.width} × ${image.height}`],
  ['Megapixels', (image) => (image.megapixels < 0.01 ? '<0.01' : `${image.megapixels}`)],
  ['Resolution', (image) => (image.dpi ? `${image.dpi[0]} × ${image.dpi[1]} DPI` : null)],
  ['Channels', (image) => CHANNELS[image.channels] ?? `${image.channels}`],
  ['Color mode', (image) => image.color_mode],
  ['Bit depth', (image) => `${image.bit_depth} bit`],
  ['Format', (image) => image.format],
  ['File size', (image) => (image.size_bytes ? fileSize(image.size_bytes) : null)],
  ['Mean brightness', (image) => `${image.statistics.mean}`],
  ['Contrast', (image) => `${image.statistics.std}`],
];

/** Image details, next to those of the image it was made from. */
export function InfoPanel({ entry, before }: { entry: Entry; before: Entry | null }) {
  const { origin } = entry;
  return (
    <section className={`panel ${classes.panel}`} aria-label="Image information">
      <h2 className={classes.title}>Image information</h2>
      <p className={classes.name} title={entry.image.name}>{entry.image.name}</p>
      <table className={`${classes.table} tabular`}>
        {before && (
          <thead>
            <tr>
              <td />
              <th scope="col">Before</th>
              <th scope="col">After</th>
            </tr>
          </thead>
        )}
        <tbody>
          {ROWS.map(([label, read]) => {
            const value = read(entry.image);
            const old = before && read(before.image);
            // Results are not files yet, so they have no format, size, or DPI.
            if (before && value === null && old === null) return null;
            return (
              <tr key={label}>
                <th scope="row">{label}</th>
                {before && <td>{old ?? '–'}</td>}
                <td data-changed={(before && value !== null && old !== value) || undefined}>
                  {value ?? (before ? '–' : 'Not in file')}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {origin && (
        <ul className={classes.notes}>
          {origin.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
          <li>Processed in {origin.elapsedMs < 1 ? 'less than 1' : Math.round(origin.elapsedMs)} ms.</li>
        </ul>
      )}
    </section>
  );
}
