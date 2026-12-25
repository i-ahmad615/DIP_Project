import { Loader } from '@mantine/core';
import { useEffect, useRef, useState, type PointerEvent, type ReactNode } from 'react';
import { PREVIEW_SIZE } from '../api/client';
import { canRetry, textOf } from '../api/errors';
import type { Entry } from '../store';
import classes from './ImagePane.module.css';
import { Problem } from './Problem';
import { ServerImage } from './ServerImage';
import { useSize, type ZoomControl } from './useZoom';

/** Longest sides of the previews, lightest first. */
const PREVIEW_SIZES = [PREVIEW_SIZE, 4096];
/** From this scale on, single pixels can be seen. */
const PIXELS_VISIBLE = 1.6;

interface Props {
  entry: Entry;
  zoom: ZoomControl;
  label?: ReactNode;
  labelSide?: 'left' | 'right';
}

/** Shows an image fitted to the pane, with wheel zoom and drag to move. */
export function ImagePane({ entry, zoom, label, labelSide = 'left' }: Props) {
  const { ref, size } = useSize<HTMLDivElement>();
  const dragging = useRef(false);
  const { image } = entry;

  // React's own wheel handler cannot stop the page from scrolling.
  const { zoomBy } = zoom;
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      const box = element.getBoundingClientRect();
      zoomBy(Math.exp(-event.deltaY * 0.0016), {
        x: event.clientX - box.left - box.width / 2,
        y: event.clientY - box.top - box.height / 2,
      });
    };
    element.addEventListener('wheel', onWheel, { passive: false });
    return () => element.removeEventListener('wheel', onWheel);
  }, [ref, zoomBy]);

  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (zoom.scale === 1 || event.button !== 0) return;
    dragging.current = true;
    event.currentTarget.setPointerCapture(event.pointerId);
  };
  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    if (dragging.current) zoom.panBy(event.movementX, event.movementY, size);
  };
  const stopDragging = () => {
    dragging.current = false;
  };

  const fit = Math.min(size.width / image.width, size.height / image.height);
  const pixelScale = fit * zoom.scale;
  const width = image.width * pixelScale;
  const height = image.height * pixelScale;

  // Load the lightest preview that is sharp enough, and the exact pixels only
  // when they are enlarged so much that they can be told apart.
  const longest = Math.max(image.width, image.height);
  const shown = Math.max(width, height) * window.devicePixelRatio;
  const pixelated = pixelScale > PIXELS_VISIBLE;
  const previewSize = pixelated
    ? undefined
    : PREVIEW_SIZES.find((side) => longest <= side || shown <= side * 1.25);

  const [loaded, setLoaded] = useState('');
  /** Another preview of the same image can still be there. */
  const view = `${image.id} ${previewSize}`;
  const [failed, setFailed] = useState<{ view: string; reason: unknown } | null>(null);
  const problem = failed?.view === view ? failed : null;
  function retry() {
    setLoaded('');
    setFailed(null);
  }

  return (
    <div
      ref={ref}
      className={classes.pane}
      data-zoomed={zoom.scale > 1 || undefined}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={stopDragging}
      onPointerCancel={stopDragging}
      onDoubleClick={zoom.reset}
    >
      {size.width > 0 && !problem && (
        <ServerImage
          className={classes.image}
          imageId={image.id}
          size={previewSize}
          alt={`${entry.title}${entry.detail ? `, ${entry.detail}` : ''}`}
          draggable={false}
          onLoad={() => setLoaded(image.id)}
          onLost={(reason) => setFailed({ view, reason })}
          style={{
            width,
            height,
            transform: `translate(calc(-50% + ${zoom.x}px), calc(-50% + ${zoom.y}px))`,
            // Show enlarged pixels as they are instead of blurring them.
            imageRendering: pixelated ? 'pixelated' : 'auto',
          }}
        />
      )}
      {problem && (
        <div className={classes.problem} onPointerDown={(event) => event.stopPropagation()}>
          <Problem
            centered
            text={textOf(problem.reason)}
            onRetry={canRetry(problem.reason) ? retry : undefined}
          />
        </div>
      )}
      {loaded !== image.id && !problem && (
        <span className={classes.loading}>
          <Loader size="sm" role="status" aria-label="Loading image" />
        </span>
      )}
      {label && (
        <span className={classes.label} data-side={labelSide}>
          {label}
        </span>
      )}
    </div>
  );
}
