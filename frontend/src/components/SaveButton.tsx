import {
  ActionIcon, Button, Popover, SegmentedControl, Slider, Stack, Text, Tooltip,
} from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { IconDownload } from '@tabler/icons-react';
import { useState } from 'react';
import { saveImage } from '../api/client';
import type { SaveFormat } from '../api/types';
import type { Progress } from '../progress';
import { showError, type Entry } from '../store';
import { ProgressButton } from './ProgressButton';

const FORMATS = [
  { value: 'png', label: 'PNG' },
  { value: 'jpg', label: 'JPG' },
  { value: 'bmp', label: 'BMP' },
  { value: 'tiff', label: 'TIFF' },
];

const HINTS: Record<SaveFormat, string> = {
  png: 'Keeps every pixel exactly as it is.',
  jpg: 'Smaller file. Some fine detail is lost.',
  bmp: 'Uncompressed, so the file is large.',
  tiff: 'Keeps every pixel. Common in print and scanning.',
};

export function SaveButton({ entry, compact }: { entry: Entry; compact?: boolean }) {
  const [opened, setOpened] = useState(false);
  const [format, setFormat] = useState<SaveFormat>('png');
  const [quality, setQuality] = useState(95);
  const [progress, setProgress] = useState<Progress | null>(null);

  async function save() {
    // The server makes the file first, and cannot tell how far it is.
    setProgress({ done: 0, text: 'Preparing…' });
    try {
      const filename = await saveImage(entry.image.id, format, quality, (done) =>
        setProgress({ done }),
      );
      notifications.show({ color: 'teal', title: 'Image saved', message: filename });
      setOpened(false);
    } catch (error) {
      showError(error);
    }
    setProgress(null);
  }

  const toggle = () => setOpened(!opened);
  return (
    <Popover opened={opened} onChange={setOpened} position="bottom-end" shadow="md" width={290} trapFocus>
      <Popover.Target>
        {compact ? (
          <Tooltip label="Save">
            <ActionIcon aria-label={`Save ${entry.title}`} onClick={toggle}>
              <IconDownload size={16} />
            </ActionIcon>
          </Tooltip>
        ) : (
          <Button variant="default" leftSection={<IconDownload size={16} />} onClick={toggle}>
            Save
          </Button>
        )}
      </Popover.Target>
      <Popover.Dropdown aria-label={`Save ${entry.title}`}>
        <Stack gap="sm">
          <div>
            <Text size="sm" fw={600} truncate>{entry.title}</Text>
            <Text size="xs" c="var(--ink-soft)">
              Full size, {entry.image.width} × {entry.image.height} px
            </Text>
          </div>
          <SegmentedControl
            fullWidth
            size="xs"
            aria-label="File format"
            value={format}
            onChange={(value) => setFormat(value as SaveFormat)}
            data={FORMATS}
          />
          <Text size="xs" c="var(--ink-soft)">{HINTS[format]}</Text>
          {format === 'jpg' && (
            <div>
              <Text size="xs" fw={600} mb={6}>Quality {quality}</Text>
              <Slider
                size={4} thumbSize={16} label={null} thumbLabel="Quality" mx={8}
                min={10} max={100} step={5} value={quality} onChange={setQuality}
              />
            </div>
          )}
          <ProgressButton
            size="sm"
            progress={progress}
            task="Saving the image"
            onClick={() => void save()}
          >
            Save image
          </ProgressButton>
        </Stack>
      </Popover.Dropdown>
    </Popover>
  );
}
