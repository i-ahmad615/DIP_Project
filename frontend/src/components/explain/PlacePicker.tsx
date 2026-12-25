import type { CSSProperties, MouseEvent, ReactNode } from 'react';
import { useSize } from '../useZoom';
import classes from './PlacePicker.module.css';

interface Props {
  title: string;
  /** Size of the image in pixels. */
  width: number;
  height: number;
  /** The block that the figure shows, in pixels of this image. */
  block: { x: number; y: number; width: number; height: number };
  onPick: (x: number, y: number) => void;
  /** Gets the class that fits the image into the pane. */
  children: (className: string) => ReactNode;
}

/** A whole image with a mark on the place that is being explained. */
export function PlacePicker({ title, width, height, block, onPick, children }: Props) {
  const { ref, size } = useSize<HTMLDivElement>();
  const scale = Math.min(size.width / width, size.height / height);

  function pick(event: MouseEvent<HTMLDivElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const x = Math.floor(((event.clientX - box.left) / box.width) * width);
    const y = Math.floor(((event.clientY - box.top) / box.height) * height);
    onPick(Math.min(width - 1, Math.max(0, x)), Math.min(height - 1, Math.max(0, y)));
  }

  const side = Math.max(16, block.width * scale + 6);
  return (
    <figure className={classes.pane} style={{ '--ratio': width / height } as CSSProperties}>
      <figcaption>
        {title} <span className="muted tabular">{width} × {height} px</span>
      </figcaption>
      <div ref={ref} className={classes.space}>
        {size.width > 0 && (
          <div
            className={classes.image}
            style={{ width: width * scale, height: height * scale }}
            onClick={pick}
          >
            {children(classes.fill)}
            <span
              className={classes.mark}
              style={{
                width: side,
                height: side,
                left: (block.x + block.width / 2) * scale,
                top: (block.y + block.height / 2) * scale,
              }}
            />
          </div>
        )}
      </div>
    </figure>
  );
}
