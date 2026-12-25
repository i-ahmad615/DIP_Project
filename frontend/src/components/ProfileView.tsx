import { Button, PasswordInput, TextInput } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { useState, type FormEvent } from 'react';
import { changeOwnName, changeOwnPassword, deleteOwnAccount } from '../api/client';
import { MIN_PASSWORD, PASSWORD_RULE, TOO_SHORT } from '../passwords';
import { endSession, useSession } from '../session';
import classes from './ProfileView.module.css';
import { Window } from './Window';
import frame from './Window.module.css';

const textOf = (reason: unknown) => (reason instanceof Error ? reason.message : String(reason));

/** Sends a form, and keeps what is wrong with one of its fields. */
function useSending<Field extends string>() {
  const [error, setError] = useState<{ field: Field; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  async function send(work: () => Promise<void>, fieldOf: (text: string) => Field) {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (reason) {
      const text = textOf(reason);
      setError({ field: fieldOf(text), text });
    }
    setBusy(false);
  }

  const errorOf = (field: Field) => error?.field === field && error.text;
  return { busy, send, setError, errorOf };
}

function NameForm() {
  const name = useSession((state) => state.name) ?? '';
  const [typed, setTyped] = useState(name);
  const { busy, send, errorOf } = useSending<'name'>();

  function submit(event: FormEvent) {
    event.preventDefault();
    void send(async () => {
      const user = await changeOwnName(typed);
      useSession.setState({ name: user.name });
      setTyped(user.name);
      notifications.show({ message: 'Your name was saved.' });
    }, () => 'name');
  }

  return (
    <form className={classes.line} onSubmit={submit} noValidate>
      <TextInput
        aria-labelledby="profile-name"
        autoComplete="name"
        maxLength={60}
        value={typed}
        error={errorOf('name')}
        onChange={(event) => setTyped(event.currentTarget.value)}
      />
      <Button type="submit" loading={busy} disabled={typed.trim() === name}>Save name</Button>
    </form>
  );
}

function PasswordForm() {
  const email = useSession((state) => state.email);
  const [current, setCurrent] = useState('');
  const [password, setPassword] = useState('');
  const { busy, send, setError, errorOf } = useSending<'current' | 'password'>();

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!current) {
      setError({ field: 'current', text: 'Enter your current password.' });
      return;
    }
    if (password.length < MIN_PASSWORD) {
      setError({ field: 'password', text: TOO_SHORT });
      return;
    }
    void send(async () => {
      await changeOwnPassword(current, password);
      setCurrent('');
      setPassword('');
      notifications.show({ message: 'Your password was changed.' });
    }, (text) => (/^a password/i.test(text) ? 'password' : 'current'));
  }

  return (
    <form className={classes.form} onSubmit={submit} noValidate>
      {/* So that the browser saves the new password for the right account. */}
      <input type="email" autoComplete="username" value={email ?? 'admin'} readOnly hidden />
      <PasswordInput
        label="Current password"
        autoComplete="current-password"
        value={current}
        error={errorOf('current')}
        onChange={(event) => setCurrent(event.currentTarget.value)}
      />
      <PasswordInput
        label="New password"
        description={PASSWORD_RULE}
        autoComplete="new-password"
        value={password}
        error={errorOf('password')}
        onChange={(event) => setPassword(event.currentTarget.value)}
      />
      <Button type="submit" loading={busy}>Change password</Button>
    </form>
  );
}

function DeleteForm({ onClose }: { onClose: () => void }) {
  const [password, setPassword] = useState('');
  const { busy, send, setError, errorOf } = useSending<'password'>();

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!password) {
      setError({ field: 'password', text: 'Enter your password.' });
      return;
    }
    void send(async () => {
      await deleteOwnAccount(password);
      // The page then deletes what is left in the browser, in all tabs.
      endSession('deleted');
    }, () => 'password');
  }

  return (
    <form onSubmit={submit} noValidate>
      <p className={frame.text}>
        Your account, your images, and your history will be deleted. This cannot be undone.
      </p>
      <PasswordInput
        mt="md"
        label="Your password"
        autoComplete="current-password"
        data-autofocus
        value={password}
        error={errorOf('password')}
        onChange={(event) => setPassword(event.currentTarget.value)}
      />
      <div className={frame.buttons}>
        <Button variant="default" onClick={onClose}>Cancel</Button>
        <Button type="submit" color="red" loading={busy}>Delete account</Button>
      </div>
    </form>
  );
}

/** The own account: the name, the password, and the way out. */
export function ProfileView() {
  const { email, admin } = useSession();
  const [deleting, setDeleting] = useState(false);
  const close = () => setDeleting(false);

  return (
    <div className={classes.page}>
      <h1>My profile</h1>
      <p className={classes.intro}>
        You log in with <strong>{email ?? 'admin'}</strong>
        {admin && ' and are an administrator'}.
      </p>
      <section aria-labelledby="profile-name">
        <div>
          <h2 id="profile-name">Name</h2>
          <p>Shown in the menu and to administrators.</p>
        </div>
        <NameForm />
      </section>
      <section aria-labelledby="profile-password">
        <div>
          <h2 id="profile-password">Password</h2>
          <p>A new password logs you out on all other devices.</p>
        </div>
        <PasswordForm />
      </section>
      <section aria-labelledby="profile-delete">
        <div>
          <h2 id="profile-delete">Delete account</h2>
          <p>You can sign up again later with the same email address.</p>
        </div>
        <div>
          <Button color="red" variant="light" onClick={() => setDeleting(true)}>
            Delete my account
          </Button>
        </div>
      </section>
      <Window opened={deleting} onClose={close} title="Delete your account?">
        <DeleteForm onClose={close} />
      </Window>
    </div>
  );
}
