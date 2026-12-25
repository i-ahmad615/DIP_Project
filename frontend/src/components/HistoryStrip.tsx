import { ActionIcon, Button, Group, Popover, Text, Tooltip } from '@mantine/core';
import { IconCheck, IconTrash, IconX } from '@tabler/icons-react';
import { useEffect, useRef, useState } from 'react';
import { useAddress } from '../address';
import { MAX_COMPARE, useStore, type Entry } from '../store';
import classes from './HistoryStrip.module.css';
import { ServerImage } from './ServerImage';

function Card({ entry }: { entry: Entry }) {
  const id = entry.image.id;
  const comparing = useAddress((state) => state.page === 'compare');
  const active = useStore((state) =>
    comparing ? state.compareIds.includes(id) : state.selectedId === id,
  );
  const isInput = useStore((state) => state.inputId === id);
  const select = useStore((state) => state.select);
  const toggleCompare = useStore((state) => state.toggleCompare);
  const remove = useStore((state) => state.remove);

  const ref = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (active && !comparing) ref.current?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }, [active, comparing]);

  return (
    <li ref={ref} className={classes.card} data-active={active || undefined}>
      <button
        type="button"
        className={classes.open}
        aria-pressed={active}
        onClick={() => (comparing ? toggleCompare(id) : select(id))}
      >
        <span className={classes.thumb}>
          <ServerImage imageId={id} size={160} alt="" loading="lazy" />
          {comparing && active && (
            <span className={classes.check}><IconCheck size={13} stroke={3} /></span>
          )}
        </span>
        <span className={classes.text}>
          <span className={`${classes.title} truncate`}>{entry.title}</span>
          <span className="truncate muted" title={entry.detail}>
            {!comparing && isInput ? 'Current input' : entry.detail || 'No settings'}
          </span>
        </span>
      </button>
      <ActionIcon
        size={20}
        className={classes.remove}
        aria-label={`Remove ${entry.title}`}
        onClick={() => remove([id])}
      >
        <IconX size={13} />
      </ActionIcon>
    </li>
  );
}

export function HistoryStrip() {
  const entries = useStore((state) => state.entries);
  const comparing = useAddress((state) => state.page === 'compare');
  const remove = useStore((state) => state.remove);
  const [asking, setAsking] = useState(false);
  const results = entries.filter((entry) => entry.origin);

  return (
    <section className={`${classes.strip} glass`} aria-label="History">
      <div className={classes.header}>
        <h2 className={classes.heading}>History</h2>
        <span className="muted">
          {comparing ? `Pick up to ${MAX_COMPARE}` : `${results.length} result${results.length === 1 ? '' : 's'}`}
        </span>
        <Popover opened={asking} onChange={setAsking} position="top-start" shadow="md" trapFocus>
          <Popover.Target>
            <Tooltip label="Remove all results">
              <ActionIcon
                size="sm"
                aria-label="Remove all results"
                disabled={results.length === 0}
                onClick={() => setAsking(!asking)}
              >
                <IconTrash size={15} />
              </ActionIcon>
            </Tooltip>
          </Popover.Target>
          <Popover.Dropdown aria-label="Remove all results">
            <Text size="sm">Remove all {results.length} results? Uploaded images stay.</Text>
            <Group gap="xs" mt="sm">
              <Button
                size="xs"
                color="red"
                onClick={() => {
                  remove(results.map((entry) => entry.image.id));
                  setAsking(false);
                }}
              >
                Remove results
              </Button>
              <Button size="xs" variant="default" onClick={() => setAsking(false)}>
                Cancel
              </Button>
            </Group>
          </Popover.Dropdown>
        </Popover>
      </div>
      <ul className={classes.list}>
        {entries.map((entry) => (
          <Card key={entry.image.id} entry={entry} />
        ))}
      </ul>
    </section>
  );
}
