import { Loader } from '@mantine/core';
import { useEffect, useRef, useState, type PointerEvent, type ReactNode } from 'react';
import type { Entry } from '../store';
import classes from './ImagePane.module.css';
import { ServerImage } from './ServerImage';
import { useSize, type ZoomControl } from './useZoom';

const PREVIEW_SIZE = 1600;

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

  // Load all pixels only when the reduced preview is no longer sharp enough.
  const longest = Math.max(image.width, image.height);
  const shown = Math.max(width, height) * window.devicePixelRatio;
  const reduced = longest > PREVIEW_SIZE && shown <= PREVIEW_SIZE * 1.25;

  const [loaded, setLoaded] = useState('');
  const [lost, setLost] = useState('');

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
      {size.width > 0 && (
        <ServerImage
          className={classes.image}
          imageId={image.id}
          size={reduced ? PREVIEW_SIZE : undefined}
          alt={`${entry.title}${entry.detail ? `, ${entry.detail}` : ''}`}
          draggable={false}
          onLoad={() => setLoaded(image.id)}
          onLost={() => setLost(image.id)}
          style={{
            width,
            height,
            transform: `translate(calc(-50% + ${zoom.x}px), calc(-50% + ${zoom.y}px))`,
            // Show enlarged pixels as they are instead of blurring them.
            imageRendering: pixelScale > 1.6 ? 'pixelated' : 'auto',
          }}
        />
      )}
      {loaded !== image.id && (
        <span className={classes.loading}>
          {lost === image.id ? (
            'This image is no longer on the server. Upload it again to continue.'
          ) : (
            <Loader size="sm" role="status" aria-label="Loading image" />
          )}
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
