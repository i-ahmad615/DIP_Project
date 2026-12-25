import { Button, Pagination, SegmentedControl, Select, TextInput } from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { IconRefresh, IconSearch, IconTrash } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { clearActivity, listActivity } from '../api/client';
import type { Activity, ActivityGroup, ActivityPage } from '../api/types';
import { showError } from '../store';
import classes from './ActivityView.module.css';
import { Window } from './Window';
import frame from './Window.module.css';

const GROUPS: { value: ActivityGroup | 'all'; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'logins', label: 'Logins' },
  { value: 'signups', label: 'Sign-ups' },
  { value: 'users', label: 'Users' },
  { value: 'images', label: 'Images' },
];
const SIZES = ['25', '50', '100'];

/** What happened, in words. The details are shown below it. */
const TEXTS: Record<string, (target: string) => string> = {
  renamed: (target) => `Changed the name to ${target}`,
  password_changed: () => 'Changed the password',
  account_deleted: () => 'Deleted the own account',
  email_added: (target) => `Added the email address of ${target}`,
  login: () => 'Logged in',
  failed: () => 'Wrong email or password',
  blocked: () => 'Blocked after too many tries',
  logout: () => 'Logged out',
  idle: () => 'Logged out automatically',
  signup_code: () => 'Asked for a code to sign up',
  signup: () => 'Signed up',
  reset_code: () => 'Asked for a code for a new password',
  reset: () => 'Chose a new password',
  closed: () => 'Started maintenance',
  opened: () => 'Ended maintenance',
  cleared: () => 'Cleared the activity log',
  user_added: (target) => `Added the user ${target}`,
  made_admin: (target) => `Made ${target} an administrator`,
  made_user: (target) => `Took the administrator role from ${target}`,
  password_set: (target) => `Set a new password for ${target}`,
  user_deleted: (target) => `Deleted the user ${target}`,
  upload: (target) => `Uploaded an image (${target})`,
  sample: (target) => `Opened the sample “${target}”`,
  technique: (target) => `Applied ${target}`,
  download: (target) => `Downloaded an image (${target})`,
};
const REFUSED = ['failed', 'blocked'];

const day = new Intl.DateTimeFormat('en-US', { dateStyle: 'medium' });
const time = new Intl.DateTimeFormat('en-US', { timeStyle: 'medium' });

function detailsOf({ kind, target, detail }: Activity) {
  // Older entries have the email address of somebody who signs up here.
  const address = kind === 'signup' || kind === 'signup_code' ? target : '';
  return [address, detail].filter(Boolean).join(' · ');
}

/** Names are not unique, so the log has the email address behind them: "Sara <sara@…>". */
function split(person: string): [name: string, email: string] {
  const found = /^(.+) <([^<>]+)>$/.exec(person);
  return found ? [found[1], found[2]] : [person, ''];
}

function Row({ entry }: { entry: Activity }) {
  const date = new Date(entry.time);
  const details = detailsOf(entry);
  const [name, email] = split(entry.person);
  const [target, address] = split(entry.target);
  return (
    <tr>
      <td className={classes.time}>
        <time dateTime={date.toISOString()}>
          {day.format(date)} <span>{time.format(date)}</span>
        </time>
      </td>
      <th scope="row">
        {name || <span className="muted">Unknown</span>}
        {email && <span className={classes.small}>{email}</span>}
      </th>
      <td className={classes.what}>
        <span data-refused={REFUSED.includes(entry.kind) || undefined}>
          {(TEXTS[entry.kind] ?? (() => entry.kind))(address ? `${target} (${address})` : target)}
        </span>
        {details && <span className={classes.small}>{details}</span>}
      </td>
      <td className={classes.from}>
        {entry.browser || 'Unknown browser'}
        <span className={classes.small}>{entry.address}</span>
      </td>
    </tr>
  );
}

/** Deletes the whole log, after asking. */
function ClearLog({ onCleared }: { onCleared: () => void }) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const close = () => setAsking(false);

  async function clear() {
    setBusy(true);
    try {
      await clearActivity();
      onCleared();
    } catch (error) {
      showError(error);
    }
    setBusy(false);
    close();
  }

  return (
    <>
      <Button
        variant="default"
        leftSection={<IconTrash size={18} aria-hidden />}
        onClick={() => setAsking(true)}
      >
        Clear log
      </Button>
      <Window opened={asking} onClose={close} title="Clear the activity log?">
        <p className={frame.text}>
          All entries will be deleted, not only the ones shown here. This cannot be undone. One new
          entry will say who cleared the log.
        </p>
        <div className={frame.buttons}>
          <Button variant="default" data-autofocus onClick={close}>Cancel</Button>
          <Button color="red" loading={busy} onClick={() => void clear()}>Clear log</Button>
        </div>
      </Window>
    </>
  );
}

/** Where administrators see who did what, and when. */
export function ActivityView() {
  const [group, setGroup] = useState<ActivityGroup | 'all'>('all');
  const [typed, setTyped] = useState('');
  const [search] = useDebouncedValue(typed.trim(), 350);
  const [size, setSize] = useState(SIZES[0]);
  const [page, setPage] = useState(1);
  const [round, setRound] = useState(0);
  const [found, setFound] = useState<ActivityPage | null>(null);
  const [busy, setBusy] = useState(true);
  const [problem, setProblem] = useState('');

  useEffect(() => {
    const stop = new AbortController();
    const filter = { page, size: Number(size), group: group === 'all' ? null : group, search };
    setBusy(true);
    listActivity(filter, stop.signal).then(
      (result) => {
        setFound(result);
        setProblem('');
        setBusy(false);
      },
      (error: unknown) => {
        if (stop.signal.aborted) return;
        setProblem(error instanceof Error ? error.message : String(error));
        setBusy(false);
      },
    );
    return () => stop.abort();
  }, [page, size, group, search, round]);

  /** Another filter starts again with the newest entries. */
  const change = <T,>(set: (value: T) => void) => (value: T) => {
    set(value);
    setPage(1);
  };
  const refresh = () => change(setRound)(round + 1);
  const pages = found ? Math.ceil(found.total / Number(size)) : 0;
  const shown = found?.page ?? 1;
  const first = (shown - 1) * Number(size) + 1;

  return (
    <div className={classes.page}>
      <div className={classes.top}>
        <h1>Activity</h1>
        <ClearLog onCleared={refresh} />
      </div>
      <p className={classes.intro}>
        Who logged in, what changed, and which techniques were used, with the newest first. Entries
        are kept for up to 90 days.
      </p>

      <div className={classes.filters}>
        <SegmentedControl
          aria-label="Kind of activity"
          className={classes.groups}
          data={GROUPS}
          value={group}
          onChange={(value) => change(setGroup)(value as ActivityGroup | 'all')}
        />
        <TextInput
          className={classes.search}
          type="search"
          aria-label="Search the activity"
          placeholder="Name, email, or technique"
          leftSection={<IconSearch size={18} aria-hidden />}
          maxLength={100}
          value={typed}
          onChange={(event) => change(setTyped)(event.currentTarget.value)}
        />
        <Button
          variant="default"
          leftSection={<IconRefresh size={18} aria-hidden />}
          onClick={refresh}
        >
          Refresh
        </Button>
      </div>

      {problem && (
        <p role="alert">
          {problem} <Button size="xs" variant="default" onClick={refresh}>Try again</Button>
        </p>
      )}
      {!found && !problem && <p className="muted">Loading the activity…</p>}
      {found && found.entries.length === 0 && (
        <p className={classes.empty} role="status">
          {search || group !== 'all' ? 'Nothing fits this filter.' : 'Nothing has happened yet.'}
        </p>
      )}
      {found && found.entries.length > 0 && (
        <>
          <table className={classes.table} aria-busy={busy}>
            <caption className={classes.hidden}>Activity, page {shown} of {pages}</caption>
            <thead>
              <tr>
                <th scope="col">Time</th>
                <th scope="col">User</th>
                <th scope="col">What happened</th>
                <th scope="col">From</th>
              </tr>
            </thead>
            <tbody>
              {found.entries.map((entry) => <Row key={entry.id} entry={entry} />)}
            </tbody>
          </table>
          <div className={classes.footer}>
            <p className="tabular" role="status">
              {first} to {first + found.entries.length - 1} of {found.total.toLocaleString('en-US')}
            </p>
            {pages > 1 && (
              <Pagination
                total={pages}
                value={shown}
                onChange={setPage}
                siblings={1}
                boundaries={1}
                radius="xl"
                getControlProps={(control) => ({ 'aria-label': `${control} page` })}
                getItemProps={(number) => ({ 'aria-label': `Page ${number}` })}
              />
            )}
            <Select
              className={classes.size}
              size="sm"
              label="Rows"
              data={SIZES}
              value={size}
              allowDeselect={false}
              onChange={(value) => change(setSize)(value ?? SIZES[0])}
            />
          </div>
        </>
      )}
    </div>
  );
}
