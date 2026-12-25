import { ActionIcon, Button, TextInput, UnstyledButton } from '@mantine/core';
import { IconEye, IconEyeOff, IconLockFilled, IconUserFilled } from '@tabler/icons-react';
import { useEffect, useState, type FormEvent } from 'react';
import crest from '../assets/crest.webp';
import { currentSession, signIn } from '../api/client';
import { PROJECT } from '../project';
import { useSession } from '../session';
import { useStore } from '../store';
import { CoverPicture } from './CoverPicture';
import { AboutUs, ContactAdmin } from './SignInDialogs';
import classes from './SignIn.module.css';

const field = { input: classes.input, section: classes.section, error: classes.error };

function SignInForm({ onContact }: { onContact: () => void }) {
  const { hasAccounts, expired } = useSession();
  const enter = useStore((state) => state.enter);
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [visible, setVisible] = useState(false);
  const [forgot, setForgot] = useState(false);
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

  const nameLabel = hasAccounts ? 'Username' : 'Name or roll number';
  const Eye = visible ? IconEyeOff : IconEye;

  return (
    <form className={classes.form} onSubmit={(event) => void submit(event)} noValidate>
      {expired && !error && (
        <p className={classes.hint}>Your session has ended. Log in again to continue.</p>
      )}
      <TextInput
        classNames={field}
        aria-label={nameLabel}
        placeholder={nameLabel}
        rightSection={<IconUserFilled size={20} aria-hidden />}
        rightSectionWidth={56}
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
        <TextInput
          classNames={field}
          aria-label="Password"
          placeholder="Password"
          type={visible ? 'text' : 'password'}
          rightSection={
            <>
              {password && (
                <ActionIcon
                  className={classes.eye}
                  size={32}
                  aria-label={visible ? 'Hide password' : 'Show password'}
                  onClick={() => setVisible(!visible)}
                >
                  <Eye size={20} />
                </ActionIcon>
              )}
              <IconLockFilled size={20} aria-hidden />
            </>
          }
          rightSectionPointerEvents="all"
          rightSectionWidth={password ? 92 : 56}
          name="password"
          autoComplete="current-password"
          autoCapitalize="none"
          spellCheck={false}
          value={password}
          error={error?.field === 'password' && error.text}
          onChange={(event) => setPassword(event.currentTarget.value)}
        />
      )}
      {hasAccounts && (
        <UnstyledButton
          className={classes.forgot}
          aria-expanded={forgot}
          aria-controls="forgot-password"
          onClick={() => setForgot(!forgot)}
        >
          Forgot password?
        </UnstyledButton>
      )}
      <div id="forgot-password" className={classes.help} hidden={!forgot}>
        <p>The admin can set a new password for you.</p>
        <Button classNames={{ root: classes.contact }} onClick={onContact}>Contact admin</Button>
      </div>
      {error?.field === 'all' && <p role="alert" className={classes.error}>{error.text}</p>}
      <Button type="submit" classNames={{ root: classes.submit }} loading={busy}>Login</Button>
    </form>
  );
}

/** The login card, in front of a photo that shows what the project does. */
export function SignIn() {
  const [dialog, setDialog] = useState<'about' | 'contact' | null>(null);
  const close = () => setDialog(null);

  return (
    <>
      <main className={classes.page}>
        <CoverPicture />
        <div className={classes.card}>
          <header className={classes.project}>
            <img src={crest} alt="Crest of Lahore Garrison University" width={68} height={68} />
            <p>
              {PROJECT.university}
              <strong>{PROJECT.title}</strong>
            </p>
          </header>
          <h1>Login</h1>
          <SignInForm onContact={() => setDialog('contact')} />
          <p className={classes.about}>
            Who made this project?{' '}
            <UnstyledButton onClick={() => setDialog('about')}>About us</UnstyledButton>
          </p>
        </div>
      </main>
      <AboutUs opened={dialog === 'about'} onClose={close} />
      <ContactAdmin opened={dialog === 'contact'} onClose={close} />
    </>
  );
}
