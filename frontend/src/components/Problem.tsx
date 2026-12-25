import { Button } from '@mantine/core';
import classes from './Problem.module.css';

interface Props {
  text: string;
  /** Without it, trying again would not help. */
  onRetry?: () => void;
  /** For the middle of an empty area. */
  centered?: boolean;
}

/** What went wrong while something was loaded, and a way to go on from there. */
export function Problem({ text, onRetry, centered }: Props) {
  return (
    <div className={classes.problem} data-centered={centered || undefined} role="alert">
      <span>{text}</span>
      {onRetry && <Button size="xs" variant="default" onClick={onRetry}>Try again</Button>}
    </div>
  );
}
