import type { ReactNode } from 'react';
import crest from '../assets/crest.webp';
import { PROJECT } from '../project';
import { CoverPicture } from './CoverPicture';
import classes from './CoverCard.module.css';

/** A card in front of a photo that shows what the project does. Used before logging in. */
export function CoverCard({ children }: { children: ReactNode }) {
  return (
    <main className={classes.page}>
      <CoverPicture />
      <div className={classes.card}>
        <header className={classes.project}>
          <img src={crest} alt="Crest of Lahore Garrison University" width={68} height={68} />
          <p>
            {PROJECT.university}
            <strong>{PROJECT.title}</strong>
          </p>
        </header>
        {children}
      </div>
    </main>
  );
}
