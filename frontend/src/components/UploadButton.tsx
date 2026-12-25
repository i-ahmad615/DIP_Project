import { Button, FileButton, type ButtonProps } from '@mantine/core';
import { IconUpload } from '@tabler/icons-react';
import { useStore } from '../store';

export const ACCEPTED = 'image/png,image/jpeg,image/bmp,image/tiff,image/webp,.tif,.tiff,.bmp';

export function UploadButton(props: ButtonProps & { 'data-autofocus'?: boolean }) {
  const upload = useStore((state) => state.upload);
  const uploading = useStore((state) => state.uploading);
  return (
    <FileButton accept={ACCEPTED} multiple onChange={(files) => void upload(files)}>
      {(file) => (
        <Button
          {...props}
          {...file}
          loading={uploading}
          leftSection={<IconUpload size={16} />}
        >
          Upload image
        </Button>
      )}
    </FileButton>
  );
}
