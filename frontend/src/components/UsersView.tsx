import { Button, Checkbox, Modal, PasswordInput, Select, TextInput } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { useEffect, useState, type FormEvent } from 'react';
import { addUser, changeUser, deleteUser, listUsers } from '../api/client';
import type { User } from '../api/types';
import { useSession } from '../session';
import { showError } from '../store';
import classes from './UsersView.module.css';

const MIN_PASSWORD = 6;
const ROLES = [
  { value: 'user', label: 'User' },
  { value: 'admin', label: 'Administrator' },
];

const day = new Intl.DateTimeFormat('en-US', { dateStyle: 'medium' });
const textOf = (reason: unknown) => (reason instanceof Error ? reason.message : String(reason));
const tooShort = `Use at least ${MIN_PASSWORD} characters.`;

function AddUser({ onAdded }: { onAdded: (user: User) => void }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [admin, setAdmin] = useState(false);
  const [error, setError] = useState<{ field: 'username' | 'password'; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!username.trim()) {
      setError({ field: 'username', text: 'Enter a username.' });
      return;
    }
    if (password.length < MIN_PASSWORD) {
      setError({ field: 'password', text: tooShort });
      return;
    }
    setBusy(true);
    setError(null);
    try {
      onAdded(await addUser({ username, password, admin }));
      setUsername('');
      setPassword('');
      setAdmin(false);
    } catch (reason) {
      const text = textOf(reason);
      setError({ field: /^a password/i.test(text) ? 'password' : 'username', text });
    }
    setBusy(false);
  }

  return (
    <form className={classes.form} onSubmit={(event) => void submit(event)} noValidate>
      <TextInput
        label="Username"
        description="For example, a roll number"
        autoComplete="off"
        maxLength={40}
        value={username}
        error={error?.field === 'username' && error.text}
        onChange={(event) => setUsername(event.currentTarget.value)}
      />
      <PasswordInput
        label="Password"
        description={`At least ${MIN_PASSWORD} characters`}
        autoComplete="new-password"
        value={password}
        error={error?.field === 'password' && error.text}
        onChange={(event) => setPassword(event.currentTarget.value)}
      />
      <Checkbox
        className={classes.admin}
        label="Administrator"
        checked={admin}
        onChange={(event) => setAdmin(event.currentTarget.checked)}
      />
      <Button type="submit" className={classes.submit} loading={busy}>Add user</Button>
    </form>
  );
}

function NewPassword({ user, onClose }: { user: User; onClose: () => void }) {
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (password.length < MIN_PASSWORD) {
      setError(tooShort);
      return;
    }
    setBusy(true);
    try {
      await changeUser(user.id, { password });
      notifications.show({ message: `${user.username} has a new password.` });
      onClose();
    } catch (reason) {
      setError(textOf(reason));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={(event) => void submit(event)} noValidate>
      <PasswordInput
        label="New password"
        description={`At least ${MIN_PASSWORD} characters. The old one stops working right away.`}
        autoComplete="new-password"
        data-autofocus
        value={password}
        error={error}
        onChange={(event) => setPassword(event.currentTarget.value)}
      />
      <div className={classes.buttons}>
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
      <p className={classes.question}>
        {user.username} can no longer log in. This cannot be undone
        {user.email && ', but the same person can sign up again'}.
      </p>
      <div className={classes.buttons}>
        <Button variant="default" data-autofocus onClick={onClose}>Cancel</Button>
        <Button color="red" loading={busy} onClick={() => void remove()}>Delete user</Button>
      </div>
    </>
  );
}

/** Where administrators add users and decide who else is an administrator. */
export function UsersView() {
  const me = useSession((state) => state.name);
  const hasEmails = useSession((state) => state.hasEmails);
  const [users, setUsers] = useState<User[] | null>(null);
  const [problem, setProblem] = useState('');
  const [dialog, setDialog] = useState<{ kind: 'password' | 'delete'; user: User } | null>(null);

  async function load() {
    setProblem('');
    try {
      setUsers(await listUsers());
    } catch (error) {
      setProblem(textOf(error));
    }
  }
  useEffect(() => void load(), []);

  async function changeRole(user: User, admin: boolean) {
    const show = (changed: User) =>
      setUsers((list) => list?.map((item) => (item.id === user.id ? changed : item)) ?? null);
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
        {hasEmails && 'Students can sign up on their own with their LGU email address. '}
        Administrators can also open this page.
      </p>
      <section aria-labelledby="add-user">
        <h2 id="add-user">Add a user</h2>
        <AddUser onAdded={(user) => setUsers((list) => [...(list ?? []), user])} />
      </section>
      <section aria-labelledby="all-users">
        <h2 id="all-users">
          All users{users && <span className="tabular"> ({users.length})</span>}
        </h2>
        {problem && (
          <p role="alert">
            {problem} <Button size="xs" variant="default" onClick={() => void load()}>Try again</Button>
          </p>
        )}
        {!users && !problem && <p className="muted">Loading the users…</p>}
        {users && (
          <table className={classes.table}>
            <thead>
              <tr>
                <th scope="col">Username</th>
                <th scope="col">Role</th>
                <th scope="col">Added</th>
                <th scope="col"><span className={classes.hidden}>Password and deletion</span></th>
              </tr>
            </thead>
            <tbody>
              {users.map((user) => {
                const isMe = user.username === me;
                return (
                  <tr key={user.id}>
                    <th scope="row">
                      {user.username}
                      {isMe && <span className="muted"> (you)</span>}
                      {user.email && <span className={classes.email}>{user.email}</span>}
                    </th>
                    <td>
                      {isMe ? (
                        'Administrator'
                      ) : (
                        <Select
                          size="sm"
                          aria-label={`Role of ${user.username}`}
                          data={ROLES}
                          value={user.admin ? 'admin' : 'user'}
                          allowDeselect={false}
                          onChange={(role) => void changeRole(user, role === 'admin')}
                        />
                      )}
                    </td>
                    <td className={classes.date}>{day.format(new Date(user.created))}</td>
                    <td className={classes.actions}>
                      <Button
                        size="sm"
                        variant="subtle"
                        aria-label={`Set password for ${user.username}`}
                        onClick={() => setDialog({ kind: 'password', user })}
                      >
                        Set password
                      </Button>
                      {!isMe && (
                        <Button
                          size="sm"
                          variant="subtle"
                          color="red"
                          aria-label={`Delete ${user.username}`}
                          onClick={() => setDialog({ kind: 'delete', user })}
                        >
                          Delete
                        </Button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>
      <Modal
        opened={dialog !== null}
        onClose={close}
        centered
        title={
          dialog?.kind === 'delete'
            ? `Delete ${dialog.user.username}?`
            : `New password for ${dialog?.user.username}`
        }
        classNames={{ content: 'glass-window', header: classes.windowHeader }}
        overlayProps={{ color: '#3a1c0c', backgroundOpacity: 0.2, blur: 3 }}
        closeButtonProps={{ 'aria-label': 'Close' }}
        attributes={{ header: { role: 'presentation' } }}
      >
        {dialog?.kind === 'password' && <NewPassword user={dialog.user} onClose={close} />}
        {dialog?.kind === 'delete' && (
          <DeleteUser
            user={dialog.user}
            onClose={close}
            onDeleted={() =>
              setUsers((list) => list?.filter((item) => item.id !== dialog.user.id) ?? null)
            }
          />
        )}
      </Modal>
    </div>
  );
}
