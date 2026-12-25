import { useCallback, useEffect, useRef, useState } from 'react';
import { explainPixels } from '../../api/client';
import { canRetry, textOf } from '../../api/errors';
import type { ColorChannel, Figure, ProcessRequest } from '../../api/types';

export interface Place {
  x: number;
  y: number;
  onResult: boolean;
}

interface Shown {
  figure: Figure;
  /** The request the figure belongs to, which can be older than the settings on screen. */
  task: ProcessRequest;
}

/** Loads the figure for a technique, and again for each new place or setting. */
export function useExplanation(taskKey: string | null, channel: ColorChannel) {
  const [shown, setShown] = useState<Shown | null>(null);
  const [picture, setPicture] = useState<string | null>(null);
  const [active, setActive] = useState(0);
  const [loading, setLoading] = useState(false);
  const [problem, setProblem] = useState<{ text: string; retry?: () => void } | null>(null);

  const turn = useRef(0);
  const pictureOf = useRef('');
  /** The place in the input. It stays the same when the technique changes. */
  const place = useRef<{ imageId: string; x: number; y: number } | null>(null);

  const load = useCallback(
    async (target: Place | null) => {
      const mine = ++turn.current;
      setProblem(null);
      if (!taskKey) {
        setShown(null);
        return;
      }
      const task = JSON.parse(taskKey) as ProcessRequest;
      const known = place.current?.imageId === task.image_id ? place.current : null;
      const at = target ?? (known && { x: known.x, y: known.y, onResult: false });
      const pictureKey = taskKey + (task.operation === 'rgb_channels' ? channel : '');
      setLoading(true);
      try {
        const figure = await explainPixels({
          ...task,
          x: at?.x ?? null,
          y: at?.y ?? null,
          on_result: at?.onResult ?? false,
          channel,
          with_picture: pictureOf.current !== pictureKey,
        });
        if (mine !== turn.current) return;
        if (figure.picture) {
          pictureOf.current = pictureKey;
          setPicture(figure.picture);
        }
        place.current = { imageId: task.image_id, x: figure.place[0], y: figure.place[1] };
        setShown({ figure, task });
        setActive(figure.active);
      } catch (reason) {
        if (mine !== turn.current) return;
        setShown(null);
        const retry = canRetry(reason) ? () => void load(target) : undefined;
        setProblem({ text: textOf(reason), retry });
      }
      setLoading(false);
    },
    [taskKey, channel],
  );

  useEffect(() => void load(null), [load]);

  return { shown, picture, active, setActive, loading, problem, load };
}
