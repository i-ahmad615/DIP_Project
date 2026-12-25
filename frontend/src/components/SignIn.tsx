import { Button, PasswordInput, TextInput } from '@mantine/core';
import { useEffect, useState, type FormEvent } from 'react';
import crest from '../assets/crest.webp';
import { currentSession, signIn } from '../api/client';
import { INSTRUCTORS, MEMBERS, PROJECT } from '../project';
import { useSession } from '../session';
import { useStore } from '../store';
import { CoverPicture } from './CoverPicture';
import classes from './SignIn.module.css';

function SignInForm() {
  const { hasAccounts, expired } = useSession();
  const enter = useStore((state) => state.enter);
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<{ field: 'name' | 'password' | 'all'; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  // Also wakes the server up while the person is still typing.
  useEffect(() => {
    currentSession().then(
      ({ accounts }) => useSession.setState({ hasAccounts: accounts }),
      () => undefined,
    );
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) {
      const text = hasAccounts ? 'Enter your username.' : 'Enter your name or roll number.';
      setError({ field: 'name', text });
      return;
    }
    if (hasAccounts && !password) {
      setError({ field: 'password', text: 'Enter your password.' });
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const user = hasAccounts
        ? await signIn(name, password)
        : { username: name.trim(), admin: false };
      await enter(user.username);
      useSession.setState({ name: user.username, admin: user.admin, expired: false });
      return;
    } catch (reason) {
      setError({ field: 'all', text: reason instanceof Error ? reason.message : String(reason) });
    }
    setBusy(false);
  }

  return (
    <form className={classes.form} onSubmit={(event) => void submit(event)} noValidate>
      <h2>Sign in</h2>
      {expired && !error && (
        <p className={classes.hint}>Your session has ended. Sign in again to continue.</p>
      )}
      <TextInput
        size="md"
        label={hasAccounts ? 'Username' : 'Name or roll number'}
        name="username"
        autoComplete="username"
        autoCapitalize="none"
        spellCheck={false}
        maxLength={60}
        value={name}
        error={error?.field === 'name' && error.text}
        onChange={(event) => setName(event.currentTarget.value)}
      />
      {hasAccounts && (
        <PasswordInput
          size="md"
          label="Password"
          name="password"
          autoComplete="current-password"
          value={password}
          error={error?.field === 'password' && error.text}
          onChange={(event) => setPassword(event.currentTarget.value)}
        />
      )}
      {error?.field === 'all' && <p role="alert" className={classes.error}>{error.text}</p>}
      <Button type="submit" size="md" loading={busy}>Sign in</Button>
    </form>
  );
}

/** The title slide of the project, with the sign-in form. */
export function SignIn() {
  return (
    <main className={classes.slide}>
      <header className={classes.title}>
        <img src={crest} alt="Crest of Lahore Garrison University" width={104} height={104} />
        <p className={classes.university}>
          <strong>{PROJECT.university}</strong>
          {PROJECT.department}
        </p>
        <h1>{PROJECT.title}</h1>
        <p className={classes.course}>
          {PROJECT.course}, {PROJECT.class}
        </p>
      </header>
      <div className={classes.cover}><CoverPicture /></div>
      <div className={classes.entry}><SignInForm /></div>
      <footer className={classes.people}>
        <section>
          <h2>Presented by</h2>
          <ul className={classes.members}>
            {MEMBERS.map(({ name, roll }) => (
              <li key={roll}>
                {name} <span className="tabular">{roll}</span>
              </li>
            ))}
          </ul>
        </section>
        <section>
          <h2>Instructors</h2>
          <ul>
            {INSTRUCTORS.map(({ name, part }) => (
              <li key={name}>
                {name} <span>{part}</span>
              </li>
            ))}
          </ul>
        </section>
      </footer>
    </main>
  );
}
