import { UnstyledButton } from '@mantine/core';
import type { ReactNode } from 'react';
import { linkTo, type Page } from '../address';
import classes from './CoverCard.module.css';

/** A sentence that ends with a link, or with a button when it does not lead to a page. */
export function LinkLine({ text, action, page, onClick }: {
  text?: ReactNode;
  action: string;
  page?: Page;
  onClick: () => void;
}) {
  return (
    <p className={classes.line}>
      {text}{' '}
      {page ? (
        <a {...linkTo(page, onClick)}>{action}</a>
      ) : (
        <UnstyledButton onClick={onClick}>{action}</UnstyledButton>
      )}
    </p>
  );
}
