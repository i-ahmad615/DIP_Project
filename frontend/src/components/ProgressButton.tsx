import { Button, VisuallyHidden, type ButtonProps } from '@mantine/core';
import type { CSSProperties, MouseEventHandler, Ref } from 'react';
import { percent, type Progress } from '../progress';
import classes from './ProgressButton.module.css';

interface Props extends ButtonProps {
  /** Fills the button from left to right, or null when there is nothing to wait for. */
  progress: Progress | null;
  /** What is going on, for people who cannot see it. */
  task: string;
  onClick?: MouseEventHandler<HTMLButtonElement>;
  ref?: Ref<HTMLButtonElement>;
}

/** A button for tasks that take a while. It keeps its size and the focus meanwhile. */
export function ProgressButton({ progress, task, onClick, className, children, ...props }: Props) {
  const label = progress && (progress.text ?? percent(progress.done));
  return (
    <>
      <Button
        {...props}
        className={`${className ?? ''} ${progress ? classes.busy : ''}`}
        aria-disabled={progress ? true : undefined}
        onClick={progress ? undefined : onClick}
      >
        {children}
        {progress && (
          <>
            {/*
              * The same words twice, so that they change their color where the green ends.
              * The green part is always as wide as the number says, so it is not animated.
              */}
            <span className={classes.rest} aria-hidden>{label}</span>
            <span
              className={classes.done}
              style={{ '--done': percent(progress.done) } as CSSProperties}
              aria-hidden
            >
              {label}
            </span>
          </>
        )}
      </Button>
      {progress && (
        <VisuallyHidden
          role="progressbar"
          aria-label={task}
          aria-valuenow={Math.floor(progress.done * 100)}
          aria-valuetext={label ?? undefined}
        />
      )}
    </>
  );
}
