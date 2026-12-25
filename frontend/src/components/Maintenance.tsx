import { Button } from '@mantine/core';
import { useEffect, useState } from 'react';
import { isUnderMaintenance } from '../api/client';
import { leave } from '../leave';
import { useSession } from '../session';
import { CoverCard } from './CoverCard';
import classes from './CoverCard.module.css';
import { LinkLine } from './LinkLine';

const AGAIN = 30_000;

/** Does not keep the session alive, because nobody has to be there. */
async function check() {
  if (document.visibilityState === 'hidden') return;
  const maintenance = await isUnderMaintenance().catch(() => true);
  if (!maintenance) useSession.setState({ maintenance });
}

/** Everybody except administrators sees this while the site is closed. */
export function Maintenance({ onLogin }: { onLogin?: () => void }) {
  const [checking, setChecking] = useState(false);

  useEffect(() => {
    void check();
    const timer = setInterval(() => void check(), AGAIN);
    document.addEventListener('visibilitychange', check);
    return () => {
      clearInterval(timer);
      document.removeEventListener('visibilitychange', check);
    };
  }, []);

  async function checkNow() {
    setChecking(true);
    // Not too quick, or nobody would see that something was done.
    await Promise.all([check(), new Promise((resolve) => setTimeout(resolve, 600))]);
    setChecking(false);
  }

  return (
    <CoverCard>
      <div className={classes.notice}>
        <h1>Under maintenance</h1>
        <p>
          We are working on the site right now. It opens here by itself as soon as we are done.
          {!onLogin && ' Your images are kept in this browser.'}
        </p>
        <Button classNames={{ root: classes.submit }} loading={checking} onClick={() => void checkNow()}>
          Check again
        </Button>
      </div>
      {onLogin ? (
        <LinkLine text="Are you an administrator?" action="Login" onClick={onLogin} />
      ) : (
        <LinkLine text="Want to use another account?" action="Log out" onClick={() => void leave()} />
      )}
    </CoverCard>
  );
}
