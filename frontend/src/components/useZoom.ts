import { useCallback, useEffect, useRef, useState } from 'react';

export const MAX_ZOOM = 24;

export interface Zoom {
  /** 1 means the image fits its pane. */
  scale: number;
  x: number;
  y: number;
}

export interface ZoomControl extends Zoom {
  /** Zoom around a point given relative to the center of the pane. */
  zoomBy: (factor: number, point?: { x: number; y: number }) => void;
  panBy: (dx: number, dy: number, pane: { width: number; height: number }) => void;
  reset: () => void;
}

const FIT: Zoom = { scale: 1, x: 0, y: 0 };

/** One zoom and position, shared by all panes that show images side by side. */
export function useZoom(resetKey: string): ZoomControl {
  const [zoom, setZoom] = useState(FIT);

  const reset = useCallback(() => setZoom(FIT), []);
  useEffect(reset, [reset, resetKey]);

  const zoomBy = useCallback((factor: number, point = { x: 0, y: 0 }) => {
    setZoom((old) => {
      const scale = Math.min(MAX_ZOOM, Math.max(1, old.scale * factor));
      if (scale < 1.01) return FIT;
      const ratio = scale / old.scale;
      return {
        scale,
        x: point.x - (point.x - old.x) * ratio,
        y: point.y - (point.y - old.y) * ratio,
      };
    });
  }, []);

  const panBy = useCallback(
    (dx: number, dy: number, pane: { width: number; height: number }) => {
      setZoom((old) => {
        const limit = (value: number, size: number) => {
          const furthest = (size * old.scale) / 2;
          return Math.min(furthest, Math.max(-furthest, value));
        };
        return {
          ...old,
          x: limit(old.x + dx, pane.width),
          y: limit(old.y + dy, pane.height),
        };
      });
    },
    [],
  );

  return { ...zoom, zoomBy, panBy, reset };
}

/** Size of an element, kept up to date. */
export function useSize<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new ResizeObserver(() =>
      setSize({ width: element.clientWidth, height: element.clientHeight }),
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return { ref, size };
}
