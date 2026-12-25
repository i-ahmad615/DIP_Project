import { Box, FileButton, type ButtonProps } from '@mantine/core';
import { IconUpload } from '@tabler/icons-react';
import { useRef } from 'react';
import { useProgress } from '../progress';
import { useStore } from '../store';
import { ProgressButton } from './ProgressButton';

export const ACCEPTED = 'image/png,image/jpeg,image/bmp,image/tiff,image/webp,.tif,.tiff,.bmp';

interface Props extends ButtonProps {
  /** Shorten the label on phones. */
  brief?: boolean;
  'data-autofocus'?: boolean;
}

export function UploadButton({ brief, ...props }: Props) {
  const upload = useStore((state) => state.upload);
  const uploading = useStore((state) => state.uploading);
  const progress = useProgress((state) => state.upload);
  const reset = useRef<() => void>(null);

  function choose(files: File[]) {
    void upload(files);
    // Otherwise, choosing the same file again after an error would do nothing.
    reset.current?.();
  }

  return (
    <FileButton accept={ACCEPTED} multiple resetRef={reset} onChange={choose}>
      {(file) => (
        <ProgressButton
          {...props}
          {...file}
          progress={progress}
          task="Uploading"
          loading={uploading && !progress}
          leftSection={<IconUpload size={16} />}
        >
          <span>
            Upload<Box component="span" visibleFrom={brief ? 'xs' : undefined}> image</Box>
          </span>
        </ProgressButton>
      )}
    </FileButton>
  );
}
