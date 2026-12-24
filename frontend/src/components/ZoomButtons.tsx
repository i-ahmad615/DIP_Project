import { ActionIcon, Group, Tooltip } from '@mantine/core';
import { IconMaximize, IconMinus, IconPlus } from '@tabler/icons-react';
import { MAX_ZOOM, type ZoomControl } from './useZoom';

export function ZoomButtons({ zoom }: { zoom: ZoomControl }) {
  return (
    <Group gap={2} wrap="nowrap">
      <Tooltip label="Zoom out">
        <ActionIcon
          aria-label="Zoom out"
          disabled={zoom.scale <= 1}
          onClick={() => zoom.zoomBy(1 / 1.5)}
        >
          <IconMinus size={16} />
        </ActionIcon>
      </Tooltip>
      <Tooltip label="Zoom in. You can also use the mouse wheel.">
        <ActionIcon
          aria-label="Zoom in"
          disabled={zoom.scale >= MAX_ZOOM}
          onClick={() => zoom.zoomBy(1.5)}
        >
          <IconPlus size={16} />
        </ActionIcon>
      </Tooltip>
      <Tooltip label="Fit to view">
        <ActionIcon aria-label="Fit to view" disabled={zoom.scale === 1} onClick={zoom.reset}>
          <IconMaximize size={16} />
        </ActionIcon>
      </Tooltip>
    </Group>
  );
}
