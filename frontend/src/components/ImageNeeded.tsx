import { Button } from '@mantine/core';
import { useState } from 'react';
import { useStore, type ImageView } from '../store';
import { UploadButton } from './UploadButton';
import { Window } from './Window';
import classes from './Window.module.css';

const REASONS: Record<ImageView, string> = {
  explain: '“How it works” shows each step of a technique with the pixels of your image.',
  compare: '“Compare” shows your images and results side by side.',
};

/** Says why a page does not open yet. After an upload from here, it opens by itself. */
export function ImageNeeded() {
  const wanted = useStore((state) => state.wanted);
  const setWanted = useStore((state) => state.setWanted);
  // The text stays while the window fades out.
  const [shown, setShown] = useState<ImageView>('explain');
  if (wanted && wanted !== shown) setShown(wanted);

  return (
    <Window opened={wanted !== null} onClose={() => setWanted(null)} title="Upload an image first">
      <p className={classes.text}>
        {REASONS[shown]} Upload a photo, or open one of the samples in Workspace.
      </p>
      <div className={classes.buttons}>
        <Button variant="default" onClick={() => setWanted(null)}>Close</Button>
        <UploadButton data-autofocus />
      </div>
    </Window>
  );
}
