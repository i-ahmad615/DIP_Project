import { FileButton, Menu, ScrollArea, UnstyledButton } from '@mantine/core';
import { IconCheck, IconSelector, IconUpload } from '@tabler/icons-react';
import { useRef } from 'react';
import { findEntry, useStore } from '../store';
import classes from './ImagePicker.module.css';
import { ServerImage } from './ServerImage';
import { ACCEPTED } from './UploadButton';

interface Props {
  label: string;
  value: string | null;
  onChange: (id: string) => void;
  onUpload: (files: File[]) => void;
  error?: string;
}

/** Chooses one of the uploaded images or results. */
export function ImagePicker({ label, value, onChange, onUpload, error }: Props) {
  const entries = useStore((state) => state.entries);
  const selected = findEntry(entries, value);
  const openFiles = useRef<() => void>(() => undefined);
  const reset = useRef<() => void>(null);

  function upload(file: File | null) {
    if (file) onUpload([file]);
    // Otherwise, choosing the same file again after an error would do nothing.
    reset.current?.();
  }

  return (
    <div>
      <div className={classes.label}>{label}</div>
      <FileButton accept={ACCEPTED} resetRef={reset} onChange={upload}>
        {(props) => {
          openFiles.current = props.onClick;
          return null;
        }}
      </FileButton>
      <Menu width="target" position="bottom-start" shadow="md">
        <Menu.Target>
          <UnstyledButton
            className={classes.target}
            data-error={error ? true : undefined}
            aria-label={
              selected
                ? `${label}: ${selected.title} ${selected.image.width} × ${selected.image.height}`
                : `${label}: Choose an image`
            }
          >
            {selected ? (
              <>
                <ServerImage imageId={selected.image.id} size={160} alt="" className={classes.thumb} />
                <span className={classes.text}>
                  <span className="truncate">{selected.title}</span>{' '}
                  <span className={`${classes.size} muted`}>
                    {selected.image.width} × {selected.image.height}
                  </span>
                </span>
              </>
            ) : (
              <span className={`${classes.text} muted`}>Choose an image</span>
            )}
            <IconSelector size={16} className="muted" />
          </UnstyledButton>
        </Menu.Target>
        <Menu.Dropdown>
          <ScrollArea.Autosize mah={280} type="auto">
            {entries.map((entry) => (
              <Menu.Item
                key={entry.image.id}
                onClick={() => onChange(entry.image.id)}
                leftSection={
                  <ServerImage
                    imageId={entry.image.id}
                    size={160}
                    alt=""
                    className={classes.thumb}
                    loading="lazy"
                  />
                }
                rightSection={entry.image.id === value ? <IconCheck size={15} /> : null}
              >
                <span className={classes.option}>
                  <span className="truncate">{entry.title}</span>
                  <span className={`${classes.size} truncate muted`}>{entry.detail}</span>
                </span>
              </Menu.Item>
            ))}
          </ScrollArea.Autosize>
          <Menu.Divider />
          <Menu.Item
            leftSection={<IconUpload size={15} />}
            onClick={() => openFiles.current()}
          >
            Upload another image
          </Menu.Item>
        </Menu.Dropdown>
      </Menu>
      {error && <p className={classes.error}>{error}</p>}
    </div>
  );
}
