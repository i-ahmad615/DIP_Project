import { Button } from '@mantine/core';
import { linkTo, titleOf, useAddress } from '../address';
import app from '../App.module.css';
import { useSession } from '../session';
import { CoverCard } from './CoverCard';
import cover from './CoverCard.module.css';
import { PixelNumber } from './PixelNumber';

const TEXT = 'There is no page at this address. Check the spelling, or start again from here.';

/** For somebody who is not logged in. */
export function NotFound() {
  return (
    <CoverCard>
      <div className={cover.notice}>
        <PixelNumber />
        <h1>Page not found</h1>
        <p>{TEXT}</p>
        <Button classNames={{ root: cover.submit }} component="a" {...linkTo('login')}>
          Go to the login page
        </Button>
      </div>
    </CoverCard>
  );
}

const ToWorkspace = () => (
  <Button component="a" {...linkTo('workspace')}>Go to Workspace</Button>
);

/** In place of the page, below the usual header. */
export function PageNotFound() {
  return (
    <main className={`${app.notice} glass`}>
      <PixelNumber />
      <h1>Page not found</h1>
      <p className="muted">{TEXT}</p>
      <ToWorkspace />
    </main>
  );
}

/** For somebody who opened the address of a page that only administrators can use. */
export function PageNotAllowed() {
  const page = useAddress((state) => state.page);
  const who = useSession((state) => state.email ?? state.name);
  return (
    <main className={`${app.notice} glass`}>
      <h1>This page is for administrators</h1>
      <p className="muted">
        You are logged in as {who}, and that account cannot open “{page && titleOf(page)}”.
      </p>
      <ToWorkspace />
    </main>
  );
}
