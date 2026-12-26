import { useState, type CSSProperties } from 'react';
import equalized from '../assets/cover/equalized.webp';
import gaussian from '../assets/cover/gaussian.webp';
import grayscale from '../assets/cover/grayscale.webp';
import original from '../assets/cover/original.webp';
import sobel from '../assets/cover/sobel.webp';
import threshold from '../assets/cover/threshold.webp';
import classes from './CoverPicture.module.css';

/**
 * The same photo, each time processed by this application. To load faster, every file is empty
 * where its band can never be. This depends on the order, WIDE, and --photo.
 */
const BANDS = [
  { label: 'Original', image: original },
  { label: 'Grayscale', image: grayscale },
  { label: 'Otsu threshold', image: threshold },
  { label: 'Histogram equalization', image: equalized },
  { label: 'Gaussian filter', image: gaussian },
  { label: 'Sobel edges', image: sobel },
];

/** How many times wider a band gets while it is pointed at. */
const WIDE = 3.2;

/** Fills the page with one photo in vertical bands, each processed by another technique. */
export function CoverPicture() {
  const [active, setActive] = useState<number | null>(null);
  const widths = BANDS.map((_, index) => (index === active ? WIDE : 1));
  const total = widths.reduce((sum, width) => sum + width, 0);
  const columns = { gridTemplateColumns: widths.map((width) => `${width}fr`).join(' ') };

  let left = 0;
  const bands = BANDS.map((band, index) => {
    const start = left;
    left += widths[index] / total;
    const clip = `inset(0 ${((1 - left) * 100).toFixed(3)}% 0 ${(start * 100).toFixed(3)}%)`;
    return { ...band, style: { clipPath: clip } satisfies CSSProperties };
  });

  return (
    <figure className={classes.cover} onMouseLeave={() => setActive(null)}>
      <div className={classes.picture}>
        {bands.map(({ label, image, style }) => (
          <img key={label} src={image} alt="" style={style} />
        ))}
        <div className={classes.targets} style={columns}>
          {BANDS.map(({ label }, index) => (
            <div
              key={label}
              onMouseEnter={() => setActive(index)}
              onClick={() => setActive(index)}
            />
          ))}
        </div>
      </div>
      <figcaption className={classes.captions} style={columns}>
        {BANDS.map(({ label }, index) => (
          <span key={label} data-active={index === active || undefined}>{label}</span>
        ))}
      </figcaption>
    </figure>
  );
}
