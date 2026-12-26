import {
  ActionIcon, Button, Checkbox, Menu, PasswordInput, Select, TextInput, Tooltip,
} from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { IconFilter, IconFilterFilled, IconSearch } from '@tabler/icons-react';
import { useEffect, useState, type FormEvent } from 'react';
import { addUser, changeUser, deleteUser, listUsers } from '../api/client';
import { textOf } from '../api/errors';
import type { User } from '../api/types';
import { PASSWORD_RULE, problemWith } from '../passwords';
import { useSession } from '../session';
import { showError, useStore } from '../store';
import { MaintenanceSwitch } from './MaintenanceControls';
import { Pages, SIZES } from './Pages';
import { Problem } from './Problem';
import classes from './UsersView.module.css';
import { Window } from './Window';
import frame from './Window.module.css';

const ROLES = [
  { value: 'user', label: 'User' },
  { value: 'admin', label: 'Administrator' },
];

const day = new Intl.DateTimeFormat('en-US', { dateStyle: 'medium' });

/** Before somebody gets the rights of an administrator. */
function ConfirmAdmin({ who, busy, onConfirm, onClose }: {
  who: string;
  busy: boolean;
  onConfirm: () => void;
  onClose: () => void;
}) {
  return (
    <>
      <p className={frame.text}>
        {who} can then add and delete users, set their passwords, see the activity of everybody,
        and close the site for maintenance.
      </p>
      <div className={frame.buttons}>
        <Button variant="default" data-autofocus onClick={onClose}>Cancel</Button>
        <Button loading={busy} onClick={onConfirm}>Make administrator</Button>
      </div>
    </>
  );
}

type AddField = 'name' | 'email' | 'password' | 'again';

/** Which field the server means. */
function fieldOf(text: string): AddField {
  if (/^a password/i.test(text)) return 'password';
  return /email/i.test(text) ? 'email' : 'name';
}

function AddUser({ onAdded }: { onAdded: (user: User) => void }) {
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [again, setAgain] = useState('');
  const [admin, setAdmin] = useState(false);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<{ field: AddField; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const errorOf = (field: AddField) => error?.field === field && error.text;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) {
      setError({ field: 'name', text: 'Enter a name.' });
      return;
    }
    if (!email.trim()) {
      setError({ field: 'email', text: 'Enter an email address.' });
      return;
    }
    const problem = problemWith(password, again);
    if (problem) {
      setError(problem);
      return;
    }
    setError(null);
    if (admin) setAsking(true);
    else void add();
  }

  async function add() {
    setBusy(true);
    try {
      onAdded(await addUser({ name, email, password, admin }));
      setName('');
      setEmail('');
      setPassword('');
      setAgain('');
      setAdmin(false);
    } catch (reason) {
      const text = textOf(reason);
      setError({ field: fieldOf(text), text });
    }
    setBusy(false);
    setAsking(false);
  }

  return (
    <form className={classes.form} onSubmit={submit} noValidate>
      <TextInput
        label="Name"
        description="Several users can have the same one"
        autoComplete="off"
        maxLength={60}
        value={name}
        error={errorOf('name')}
        onChange={(event) => setName(event.currentTarget.value)}
      />
      <TextInput
        label="Email address"
        description="To log in"
        type="email"
        autoComplete="off"
        maxLength={200}
        value={email}
        error={errorOf('email')}
        onChange={(event) => setEmail(event.currentTarget.value)}
      />
      <PasswordInput
        label="Password"
        description={PASSWORD_RULE}
        autoComplete="new-password"
        value={password}
        error={errorOf('password')}
        onChange={(event) => setPassword(event.currentTarget.value)}
      />
      <PasswordInput
        label="Confirm password"
        description="Type the same one again"
        autoComplete="new-password"
        value={again}
        error={errorOf('again')}
        onChange={(event) => setAgain(event.currentTarget.value)}
      />
      <div className={classes.finish}>
        <Checkbox
          label="Administrator"
          checked={admin}
          onChange={(event) => setAdmin(event.currentTarget.checked)}
        />
        <Button type="submit" loading={busy}>Add user</Button>
      </div>
      <Window
        opened={asking}
        onClose={() => setAsking(false)}
        title={asking && `Add ${name.trim()} as an administrator?`}
      >
        {asking && (
          <ConfirmAdmin
            who={`${name.trim()} (${email.trim()})`}
            busy={busy}
            onConfirm={() => void add()}
            onClose={() => setAsking(false)}
          />
        )}
      </Window>
    </form>
  );
}

/** For accounts from before everybody needed an address. */
function AddEmail({ user, onAdded, onClose }: {
  user: User;
  onAdded: (user: User) => void;
  onClose: () => void;
}) {
  const [email, setEmail] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      onAdded(await changeUser(user.id, { email }));
      onClose();
    } catch (reason) {
      setError(textOf(reason));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={(event) => void submit(event)} noValidate>
      <TextInput
        label="Email address"
        description="From now on, it is needed to log in"
        type="email"
        autoComplete="off"
        data-autofocus
        maxLength={200}
        value={email}
        error={error}
        onChange={(event) => setEmail(event.currentTarget.value)}
      />
      <div className={frame.buttons}>
        <Button variant="default" onClick={onClose}>Cancel</Button>
        <Button type="submit" loading={busy}>Save address</Button>
      </div>
    </form>
  );
}

function NewPassword({ user, onClose }: { user: User; onClose: () => void }) {
  const [password, setPassword] = useState('');
  const [again, setAgain] = useState('');
  const [error, setError] = useState<{ field: 'password' | 'again'; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const errorOf = (field: 'password' | 'again') => error?.field === field && error.text;

  async function submit(event: FormEvent) {
    event.preventDefault();
    const problem = problemWith(password, again);
    if (problem) {
      setError(problem);
      return;
    }
    setBusy(true);
    try {
      await changeUser(user.id, { password });
      notifications.show({ message: `${user.name} has a new password.` });
      onClose();
    } catch (reason) {
      setError({ field: 'password', text: textOf(reason) });
      setBusy(false);
    }
  }

  return (
    <form onSubmit={(event) => void submit(event)} noValidate>
      <PasswordInput
        label="New password"
        description={`${PASSWORD_RULE}. The old one stops working right away.`}
        autoComplete="new-password"
        data-autofocus
        value={password}
        error={errorOf('password')}
        onChange={(event) => setPassword(event.currentTarget.value)}
      />
      <PasswordInput
        mt="md"
        label="Confirm password"
        autoComplete="new-password"
        value={again}
        error={errorOf('again')}
        onChange={(event) => setAgain(event.currentTarget.value)}
      />
      <div className={frame.buttons}>
        <Button variant="default" onClick={onClose}>Cancel</Button>
        <Button type="submit" loading={busy}>Save password</Button>
      </div>
    </form>
  );
}

function DeleteUser({ user, onDeleted, onClose }: {
  user: User;
  onDeleted: () => void;
  onClose: () => void;
}) {
  const [busy, setBusy] = useState(false);

  async function remove() {
    setBusy(true);
    try {
      await deleteUser(user.id);
      onDeleted();
    } catch (error) {
      showError(error);
    }
    onClose();
  }

  return (
    <>
      <p className={frame.text}>
        {user.name}{user.email && ` (${user.email})`} can no longer log in. This cannot be undone
        {user.email && ', but the same person can sign up again'}.
      </p>
      <div className={frame.buttons}>
        <Button variant="default" data-autofocus onClick={onClose}>Cancel</Button>
        <Button color="red" loading={busy} onClick={() => void remove()}>Delete user</Button>
      </div>
    </>
  );
}

function MakeAdmin({ user, onConfirm, onClose }: {
  user: User;
  onConfirm: () => Promise<void>;
  onClose: () => void;
}) {
  const [busy, setBusy] = useState(false);

  async function confirm() {
    setBusy(true);
    await onConfirm();
    onClose();
  }

  return (
    <ConfirmAdmin
      who={user.email ? `${user.name} (${user.email})` : user.name}
      busy={busy}
      onConfirm={() => void confirm()}
      onClose={onClose}
    />
  );
}

/** Which accounts come first. Within the same group, and without a filter, the name decides. */
const ORDERS = [
  { value: 'admins', label: 'Administrators first' },
  { value: 'lgu', label: 'LGU email users first' },
  { value: 'others', label: 'Other users first' },
  { value: 'none', label: 'No filter' },
] as const;

type Order = (typeof ORDERS)[number]['value'];

const names = new Intl.Collator('en', { numeric: true, sensitivity: 'base' });

/** Also the addresses of departments, such as name@cs.lgu.edu.pk. */
const LGU = /@([^@]+\.)?lgu\.edu\.pk$/;

function groupOf(user: User): Order {
  if (user.admin) return 'admins';
  return LGU.test(user.email ?? '') ? 'lgu' : 'others';
}

function arrange(users: User[], order: Order) {
  const place = (user: User) => {
    const group = groupOf(user);
    if (order === 'none' || group === order) return 0;
    // The other normal users follow before the administrators.
    return order !== 'admins' && group === 'admins' ? 2 : 1;
  };
  return [...users].sort(
    (one, other) => place(one) - place(other) || names.compare(one.name, other.name) || one.id - other.id,
  );
}

/** The small button next to the word Role. */
function RoleFilter({ order, onChange }: { order: Order; onChange: (order: Order) => void }) {
  const active = order !== 'none';
  const chosen = ORDERS.find(({ value }) => value === order)?.label;
  return (
    <Menu position="bottom-start" shadow="md" width={220}>
      <Tooltip label="Filter by role">
        <Menu.Target>
          <ActionIcon
            className={classes.filter}
            size={30}
            variant={active ? 'light' : 'subtle'}
            color={active ? 'accent' : 'gray'}
            aria-label={`Filter by role: ${chosen}`}
          >
            {active ? <IconFilterFilled size={17} /> : <IconFilter size={17} />}
          </ActionIcon>
        </Menu.Target>
      </Tooltip>
      <Menu.Dropdown>
        <Menu.RadioGroup value={order} onChange={(value) => onChange(value as Order)}>
          {ORDERS.map(({ value, label }) => (
            <Menu.RadioItem key={value} value={value} closeMenuOnClick>
              {label}
            </Menu.RadioItem>
          ))}
        </Menu.RadioGroup>
      </Menu.Dropdown>
    </Menu>
  );
}

/** Whether every typed word is part of the name or the email address, in any order. */
function fits(user: User, typed: string) {
  const text = `${user.name} ${user.email ?? ''}`.toLowerCase();
  return typed.toLowerCase().split(/\s+/).every((word) => text.includes(word));
}

interface Dialog {
  kind: 'password' | 'email' | 'admin' | 'delete';
  user: User;
}

const TITLES: Record<Dialog['kind'], (name: string) => string> = {
  password: (name) => `New password for ${name}`,
  email: (name) => `Email address of ${name}`,
  admin: (name) => `Make ${name} an administrator?`,
  delete: (name) => `Delete ${name}?`,
};

/** Where administrators add users and decide who else is an administrator. */
export function UsersView() {
  const { id: me, hasEmails } = useSession();
  const setView = useStore((state) => state.setView);
  const [users, setUsers] = useState<User[] | null>(null);
  const [problem, setProblem] = useState('');
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [typed, setTyped] = useState('');
  const [order, setOrder] = useState<Order>('none');
  const [size, setSize] = useState(SIZES[0]);
  const [wanted, setWanted] = useState(1);

  const found = arrange(users?.filter((user) => fits(user, typed)) ?? [], order);
  // There can be fewer pages than a moment ago, after a user was deleted.
  const page = Math.min(wanted, Math.max(1, Math.ceil(found.length / Number(size))));
  const rows = found.slice((page - 1) * Number(size), page * Number(size));

  async function load() {
    setProblem('');
    try {
      setUsers(await listUsers());
    } catch (error) {
      setProblem(textOf(error));
    }
  }
  useEffect(() => void load(), []);

  /** Also shows the page that the new user is on. */
  function add(user: User) {
    const place = arrange([...(users ?? []), user], order).indexOf(user);
    setUsers((list) => [...(list ?? []), user]);
    setTyped('');
    setWanted(Math.floor(place / Number(size)) + 1);
  }

  const show = (changed: User) =>
    setUsers((list) => list?.map((item) => (item.id === changed.id ? changed : item)) ?? null);

  async function changeRole(user: User, admin: boolean) {
    show({ ...user, admin });
    try {
      show(await changeUser(user.id, { admin }));
    } catch (error) {
      show(user);
      showError(error);
    }
  }

  const close = () => setDialog(null);

  return (
    <div className={classes.page}>
      <h1>Users</h1>
      <p className={classes.intro}>
        Only people with an account can log in.{' '}
        {hasEmails && 'Everybody can register on their own with their email address. '}
        Administrators can also open this page and see the activity of all users.
      </p>
      <section aria-labelledby="add-user">
        <h2 id="add-user">Add a user</h2>
        <AddUser onAdded={add} />
      </section>
      <section aria-labelledby="maintenance">
        <h2 id="maintenance">Maintenance</h2>
        <MaintenanceSwitch />
      </section>
      <section aria-labelledby="all-users">
        <div className={classes.top}>
          <h2 id="all-users">
            All users
            {users && <span className="tabular"> ({users.length.toLocaleString('en-US')})</span>}
          </h2>
          {users && (
            <TextInput
              className={classes.search}
              type="search"
              aria-label="Search the users"
              placeholder="Name or email"
              leftSection={<IconSearch size={18} aria-hidden />}
              maxLength={100}
              value={typed}
              onChange={(event) => {
                setTyped(event.currentTarget.value);
                setWanted(1);
              }}
            />
          )}
        </div>
        {problem && <Problem text={problem} onRetry={() => void load()} />}
        {!users && !problem && <p className="muted">Loading the users…</p>}
        {users && found.length === 0 && (
          <p className="muted" role="status">Nobody fits this search.</p>
        )}
        {found.length > 0 && (
          <table className={classes.table}>
            <thead>
              <tr>
                <th scope="col">Name and email</th>
                <th scope="col">
                  Role
                  <RoleFilter
                    order={order}
                    onChange={(value) => {
                      setOrder(value);
                      setWanted(1);
                    }}
                  />
                </th>
                <th scope="col">Added</th>
                <th scope="col"><span className={classes.hidden}>Password and deletion</span></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((user) => {
                const isMe = user.id === me;
                const who = user.email ?? user.name;
                return (
                  <tr key={user.id}>
                    <th scope="row">
                      {user.name}
                      {isMe && <span className="muted"> (you)</span>}
                      <span className={classes.email}>{user.email ?? 'No email address'}</span>
                    </th>
                    <td>
                      {isMe ? (
                        'Administrator'
                      ) : (
                        <Select
                          size="sm"
                          aria-label={`Role of ${who}`}
                          data={ROLES}
                          value={user.admin ? 'admin' : 'user'}
                          allowDeselect={false}
                          onChange={(role) =>
                            role === 'admin'
                              ? setDialog({ kind: 'admin', user })
                              : void changeRole(user, false)
                          }
                        />
                      )}
                    </td>
                    <td className={classes.date}>{day.format(new Date(user.created))}</td>
                    <td className={classes.actions}>
                      {!user.email && (
                        <Button
                          size="sm"
                          variant="subtle"
                          aria-label={`Add email for ${who}`}
                          onClick={() => setDialog({ kind: 'email', user })}
                        >
                          Add email
                        </Button>
                      )}
                      {isMe ? (
                        <Button size="sm" variant="subtle" onClick={() => setView('profile')}>
                          My profile
                        </Button>
                      ) : (
                        <>
                          <Button
                            size="sm"
                            variant="subtle"
                            aria-label={`Set password for ${who}`}
                            onClick={() => setDialog({ kind: 'password', user })}
                          >
                            Set password
                          </Button>
                          <Button
                            size="sm"
                            variant="subtle"
                            color="red"
                            aria-label={`Delete ${who}`}
                            onClick={() => setDialog({ kind: 'delete', user })}
                          >
                            Delete
                          </Button>
                        </>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
        {found.length > 0 && (
          <Pages
            page={page}
            size={size}
            total={found.length}
            onPage={setWanted}
            onSize={(value) => {
              setSize(value);
              setWanted(1);
            }}
          />
        )}
      </section>
      <Window
        opened={dialog !== null}
        onClose={close}
        title={dialog && TITLES[dialog.kind](dialog.user.name)}
      >
        {dialog?.kind === 'password' && <NewPassword user={dialog.user} onClose={close} />}
        {dialog?.kind === 'email' && (
          <AddEmail
            user={dialog.user}
            onClose={close}
            onAdded={(user) => {
              show(user);
              if (user.id === me) useSession.setState({ email: user.email });
            }}
          />
        )}
        {dialog?.kind === 'admin' && (
          <MakeAdmin
            user={dialog.user}
            onClose={close}
            onConfirm={() => changeRole(dialog.user, true)}
          />
        )}
        {dialog?.kind === 'delete' && (
          <DeleteUser
            user={dialog.user}
            onClose={close}
            onDeleted={() =>
              setUsers((list) => list?.filter((item) => item.id !== dialog.user.id) ?? null)
            }
          />
        )}
      </Window>
    </div>
  );
}
