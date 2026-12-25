import { useEffect } from 'react';
import { useStore } from '../../store';

/** Full screen with nothing but the figure and the method, for a projector. */
export function usePresenting() {
  const presenting = useStore((state) => state.presenting);
  const setPresenting = useStore((state) => state.setPresenting);

  // The browser can also leave full screen by itself, for example with Escape.
  useEffect(() => {
    const update = () => setPresenting(document.fullscreenElement !== null);
    document.addEventListener('fullscreenchange', update);
    return () => {
      document.removeEventListener('fullscreenchange', update);
      if (document.fullscreenElement) void document.exitFullscreen();
      setPresenting(false);
    };
  }, [setPresenting]);

  const toggle = () =>
    void (document.fullscreenElement
      ? document.exitFullscreen()
      : document.documentElement.requestFullscreen()
    ).catch(() => undefined);
  return { presenting, canPresent: document.fullscreenEnabled, toggle };
}
