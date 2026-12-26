import { useEffect, useState, type CSSProperties, type MouseEvent } from 'react';
import { create } from 'zustand';
import equalized from '../assets/cover/equalized.webp';
import gaussian from '../assets/cover/gaussian.webp';
import grayscale from '../assets/cover/grayscale.webp';
import original from '../assets/cover/original.webp';
import sobel from '../assets/cover/sobel.webp';
import threshold from '../assets/cover/threshold.webp';
import wholeEqualized from '../assets/cover/whole/equalized.webp';
import wholeGaussian from '../assets/cover/whole/gaussian.webp';
import wholeGrayscale from '../assets/cover/whole/grayscale.webp';
import wholeOriginal from '../assets/cover/whole/original.webp';
import wholeSobel from '../assets/cover/whole/sobel.webp';
import wholeThreshold from '../assets/cover/whole/threshold.webp';
import classes from './CoverPicture.module.css';

/**
 * The same photo, each time processed by this application. To load faster, every `image` is empty
 * where its band can never be. This depends on the order, WIDE, and --photo. The complete picture,
 * `whole`, is only loaded for a band that is about to fill the page.
 */
const BANDS = [
  { label: 'Original', image: original, whole: wholeOriginal },
  { label: 'Grayscale', image: grayscale, whole: wholeGrayscale },
  { label: 'Otsu threshold', image: threshold, whole: wholeThreshold },
  { label: 'Histogram equalization', image: equalized, whole: wholeEqualized },
  { label: 'Gaussian filter', image: gaussian, whole: wholeGaussian },
  { label: 'Sobel edges', image: sobel, whole: wholeSobel },
];

/** How many times wider a band gets while it is pointed at. */
const WIDE = 3.2;

/** Pointing at a band for this long loads its complete picture, so that a click works at once. */
const INTEREST = 150;

/** The band that was clicked. It also stays on the other pages before the login. */
const useChosen = create<{ chosen: number | null }>(() => ({ chosen: null }));
const choose = (chosen: number | null) => useChosen.setState({ chosen });

const add = (list: number[], index: number) => (list.includes(index) ? list : [...list, index]);

/**
 * Fills the page with one photo in vertical bands, each processed by another technique. A click on
 * a band lets it fill the whole page, until the next click.
 */
export function CoverPicture() {
  const chosen = useChosen((state) => state.chosen);
  const [active, setActive] = useState<number | null>(null);
  const [wanted, setWanted] = useState<number[]>(chosen === null ? [] : [chosen]);
  const [loaded, setLoaded] = useState(wanted);
  const open = chosen !== null && loaded.includes(chosen) ? chosen : null;

  const widths = BANDS.map((_, index) => (index === active ? WIDE : 1));
  const total = widths.reduce((sum, width) => sum + width, 0);
  const columns = (shares: number[]) => ({
    gridTemplateColumns: shares.map((share) => `${share}fr`).join(' '),
  });

  let left = 0;
  const clips = widths.map((width): CSSProperties => {
    const start = left;
    left += width / total;
    const [before, after] = [start, 1 - left].map((share) => `${(share * 100).toFixed(3)}%`);
    return { clipPath: `inset(0 ${after} 0 ${before})` };
  });

  useEffect(() => {
    if (active === null) return undefined;
    const timer = setTimeout(() => setWanted((list) => add(list, active)), INTEREST);
    return () => clearTimeout(timer);
  }, [active]);

  function openBand(index: number) {
    setActive(index);
    setWanted((list) => add(list, index));
    choose(index);
  }

  function showBands({ clientX, currentTarget, detail }: MouseEvent) {
    // The second half of a double click.
    if (detail > 1) return;
    // The band below the mouse is wide again. A finger does not point at anything afterward.
    const pointing = window.matchMedia('(hover: hover)').matches;
    setActive(pointing ? Math.floor((clientX / currentTarget.clientWidth) * BANDS.length) : null);
    choose(null);
  }

  function giveUp(index: number) {
    setWanted((list) => list.filter((other) => other !== index));
    if (useChosen.getState().chosen === index) choose(null);
  }

  return (
    <figure className={classes.cover} onMouseLeave={() => setActive(null)}>
      <div className={classes.picture}>
        {BANDS.map(({ label, image }, index) => (
          <img key={label} src={image} alt="" style={clips[index]} />
        ))}
        {wanted.map((index) => (
          <img
            key={BANDS[index].label}
            className={classes.whole}
            data-open={index === open || undefined}
            src={BANDS[index].whole}
            alt=""
            style={index === open ? undefined : clips[index]}
            onLoad={() => setLoaded((list) => add(list, index))}
            onError={() => giveUp(index)}
          />
        ))}
        {open === null ? (
          <div className={classes.targets} style={columns(widths)}>
            {BANDS.map(({ label }, index) => (
              <div
                key={label}
                onPointerEnter={(event) => event.pointerType !== 'touch' && setActive(index)}
                onClick={() => openBand(index)}
              />
            ))}
          </div>
        ) : (
          <div className={classes.targets} onClick={showBands} />
        )}
      </div>
      <figcaption
        className={classes.captions}
        style={columns(open === null ? widths : BANDS.map((_, index) => (index === open ? 1 : 0)))}
      >
        {BANDS.map(({ label }, index) => (
          <span
            key={label}
            data-active={index === (open ?? active) || undefined}
            data-hidden={(open !== null && index !== open) || undefined}
          >
            {label}
          </span>
        ))}
      </figcaption>
    </figure>
  );
}
