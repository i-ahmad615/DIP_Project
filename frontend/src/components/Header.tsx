import { Button, Menu } from '@mantine/core';
import { IconChevronDown, IconLogout } from '@tabler/icons-react';
import crest from '../assets/crest.webp';
import { leave } from '../leave';
import { PROJECT } from '../project';
import { useSession } from '../session';
import { isPage, useStore, type Entry, type View } from '../store';
import classes from './Header.module.css';
import { SaveButton } from './SaveButton';
import { UploadButton } from './UploadButton';

const VIEWS: { value: View; label: string }[] = [
  { value: 'workspace', label: 'Workspace' },
  { value: 'explain', label: 'How it works' },
  { value: 'compare', label: 'Compare' },
  { value: 'about', label: 'About' },
];
const ADMIN_VIEWS: typeof VIEWS = [
  ...VIEWS,
  { value: 'users', label: 'Users' },
  { value: 'activity', label: 'Activity' },
];

function UserMenu() {
  const name = useSession((state) => state.name);

  return (
    <Menu position="bottom-end" shadow="md" width={250}>
      <Menu.Target>
        <Button
          variant="subtle"
          color="gray"
          className={classes.user}
          rightSection={<IconChevronDown size={15} />}
          aria-label={`Signed in as ${name}`}
        >
          <span className="truncate">{name}</span>
        </Button>
      </Menu.Target>
      <Menu.Dropdown>
        <Menu.Item leftSection={<IconLogout size={16} />} onClick={() => void leave()}>
          Log out
          <span className={classes.note}>Deletes your images and history</span>
        </Menu.Item>
      </Menu.Dropdown>
    </Menu>
  );
}

/** On a phone, not all views fit next to each other. */
const show = (button: HTMLButtonElement | null) =>
  button?.scrollIntoView({ block: 'nearest', inline: 'center' });

export function Header({ entry }: { entry: Entry | null }) {
  const view = useStore((state) => state.view);
  const setView = useStore((state) => state.setView);
  const compareCount = useStore((state) => state.compareIds.length);
  const admin = useSession((state) => state.admin);

  return (
    <header className={`${classes.header} glass`}>
      <img src={crest} alt="" width={44} height={44} />
      <div className={classes.name}>
        <p>{PROJECT.university}</p>
        <h1>{PROJECT.shortTitle}</h1>
      </div>
      <nav className={classes.views} aria-label="Views">
        {(admin ? ADMIN_VIEWS : VIEWS).map(({ value, label }) => (
          <button
            key={value}
            ref={value === view ? show : undefined}
            type="button"
            aria-current={value === view ? 'page' : undefined}
            onClick={() => setView(value)}
          >
            {label}
            {value === 'compare' && compareCount > 0 && ` (${compareCount})`}
          </button>
        ))}
      </nav>
      <div className={classes.actions}>
        {entry && !isPage(view) && <UploadButton variant="default" />}
        {entry && view === 'workspace' && <SaveButton entry={entry} />}
        <UserMenu />
      </div>
    </header>
  );
}
