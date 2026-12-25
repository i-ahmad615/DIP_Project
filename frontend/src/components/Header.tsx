import { Button, Menu } from '@mantine/core';
import { IconLogout, IconUserCircle } from '@tabler/icons-react';
import { linkTo, titleOf, useAddress, type View } from '../address';
import crest from '../assets/crest.webp';
import { leave } from '../leave';
import { PROJECT } from '../project';
import { useSession } from '../session';
import { useStore, worksWithImages, type Entry } from '../store';
import classes from './Header.module.css';
import { SaveButton } from './SaveButton';
import { UploadButton } from './UploadButton';

const VIEWS: View[] = ['workspace', 'explain', 'compare', 'about'];
const ADMIN_VIEWS: View[] = [...VIEWS, 'users', 'activity'];

/** What people can do with their own account. On a phone, only the icon is shown. */
function UserMenu() {
  const { name, email, hasAccounts } = useSession();
  const page = useAddress((state) => state.page);

  return (
    <Menu position="bottom-end" shadow="md" width={270}>
      <Menu.Target>
        <Button
          variant="subtle"
          color="gray"
          className={classes.user}
          rightSection={<IconUserCircle size={26} stroke={1.6} />}
          aria-label={`Signed in as ${name}`}
        >
          <span className="truncate">{name}</span>
        </Button>
      </Menu.Target>
      <Menu.Dropdown>
        {hasAccounts && (
          <Menu.Item
            component="a"
            {...linkTo('profile')}
            leftSection={<IconUserCircle size={18} />}
            aria-current={page === 'profile' ? 'page' : undefined}
          >
            My profile
            {email && <span className={`${classes.note} truncate`}>{email}</span>}
          </Menu.Item>
        )}
        <Menu.Item leftSection={<IconLogout size={18} />} onClick={() => void leave()}>
          Log out
          <span className={classes.note}>Deletes your images and history</span>
        </Menu.Item>
      </Menu.Dropdown>
    </Menu>
  );
}

/** On a phone, not all views fit next to each other. */
const show = (link: HTMLAnchorElement | null) =>
  link?.scrollIntoView({ block: 'nearest', inline: 'center' });

export function Header({ entry }: { entry: Entry | null }) {
  const page = useAddress((state) => state.page);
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
        {(admin ? ADMIN_VIEWS : VIEWS).map((view) => (
          <a
            key={view}
            ref={view === page ? show : undefined}
            aria-current={view === page ? 'page' : undefined}
            {...linkTo(view, () => setView(view))}
          >
            {titleOf(view)}
            {view === 'compare' && compareCount > 0 && ` (${compareCount})`}
          </a>
        ))}
      </nav>
      <div className={classes.actions}>
        {entry && worksWithImages(page) && <UploadButton variant="default" brief />}
        {entry && page === 'workspace' && <SaveButton entry={entry} />}
      </div>
      <UserMenu />
    </header>
  );
}
