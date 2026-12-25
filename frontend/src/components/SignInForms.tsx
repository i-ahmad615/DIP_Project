import {
  ActionIcon, Button, TextInput, UnstyledButton, type TextInputProps,
} from '@mantine/core';
import {
  IconEye, IconEyeOff, IconKeyFilled, IconLockFilled, IconMailFilled, IconUserFilled,
} from '@tabler/icons-react';
import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { askForCode, confirmCode, signIn, type CodePurpose } from '../api/client';
import type { User } from '../api/types';
import { loadApplication } from '../loadApplication';
import { useSession } from '../session';
import { useStore } from '../store';
import classes from './SignIn.module.css';

const MIN_PASSWORD = 6;
const CODE_LENGTH = 6;
/** Seconds until another code can be asked for. */
const PAUSE = 60;

/** A code that is on its way by email. */
export interface SentCode {
  purpose: CodePurpose;
  ticket: string;
  username: string;
  /** Only known when somebody signs up. */
  email?: string;
  time: number;
}

type Errors = Partial<Record<'name' | 'email' | 'code' | 'password' | 'all', string>>;

/** Checks the fields first, and then shows what the server says. */
function useForm(check: () => Errors, work: () => Promise<void>) {
  const [errors, setErrors] = useState<Errors>({});
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setErrors({});
    try {
      await action();
    } catch (reason) {
      setErrors({ all: reason instanceof Error ? reason.message : String(reason) });
    }
    setBusy(false);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const found = check();
    if (Object.keys(found).length > 0) setErrors(found);
    else void run(work);
  }

  return { errors, busy, run, submit };
}

/** Go on to the application. */
async function start(user: Pick<User, 'username' | 'admin'>) {
  await Promise.all([useStore.getState().enter(user.username), loadApplication()]);
  useSession.setState({ name: user.username, admin: user.admin, expired: false });
}

function Field({ label, icon, ...props }: TextInputProps & { label: string; icon: ReactNode }) {
  return (
    <TextInput
      classNames={{
        input: classes.input,
        section: classes.section,
        error: classes.error,
        description: classes.description,
      }}
      aria-label={label}
      placeholder={label}
      inputWrapperOrder={['input', 'description', 'error']}
      rightSection={icon}
      rightSectionWidth={56}
      autoCapitalize="none"
      spellCheck={false}
      {...props}
    />
  );
}

function PasswordField({ value, ...props }: Omit<TextInputProps, 'label'> & {
  label: string;
  value: string;
}) {
  const [visible, setVisible] = useState(false);
  const Eye = visible ? IconEyeOff : IconEye;
  return (
    <Field
      type={visible ? 'text' : 'password'}
      name="password"
      icon={
        <>
          {value && (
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
      rightSectionWidth={value ? 92 : 56}
      value={value}
      {...props}
    />
  );
}

function Problem({ text }: { text?: string }) {
  if (!text) return null;
  // Keeps a roll number, such as Fa-23/BSCS/085, on one line.
  const parts = text.split(/(\S+\/\S+)/);
  return (
    <p role="alert" className={classes.error}>
      {parts.map((part, index) =>
        index % 2 ? <span key={index} className={classes.roll}>{part}</span> : part,
      )}
    </p>
  );
}

export function LoginForm({ autoFocus, onForgot }: { autoFocus: boolean; onForgot: () => void }) {
  const { hasAccounts, expired } = useSession();
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const { errors, busy, submit } = useForm(
    () => {
      if (!name.trim()) {
        const what = hasAccounts ? 'roll number or email address' : 'name or roll number';
        return { name: `Enter your ${what}.` };
      }
      return hasAccounts && !password ? { password: 'Enter your password.' } : {};
    },
    async () =>
      start(hasAccounts ? await signIn(name, password) : { username: name.trim(), admin: false }),
  );

  return (
    <form className={classes.form} onSubmit={submit} noValidate>
      {expired && !errors.all && (
        <p className={classes.hint}>Your session has ended. Log in again to continue.</p>
      )}
      <Field
        label={hasAccounts ? 'Roll number or email' : 'Name or roll number'}
        icon={<IconUserFilled size={20} aria-hidden />}
        name="username"
        autoComplete="username"
        autoFocus={autoFocus}
        maxLength={hasAccounts ? 200 : 60}
        value={name}
        error={errors.name}
        onChange={(event) => setName(event.currentTarget.value)}
      />
      {hasAccounts && (
        <PasswordField
          label="Password"
          autoComplete="current-password"
          value={password}
          error={errors.password}
          onChange={(event) => setPassword(event.currentTarget.value)}
        />
      )}
      {hasAccounts && (
        <UnstyledButton className={classes.forgot} onClick={onForgot}>
          Forgot password?
        </UnstyledButton>
      )}
      <Problem text={errors.all} />
      <Button type="submit" classNames={{ root: classes.submit }} loading={busy}>Login</Button>
    </form>
  );
}

export function SignUpForm({ onSent }: { onSent: (code: SentCode) => void }) {
  const [email, setEmail] = useState('');
  const [roll, setRoll] = useState('');
  const { errors, busy, submit } = useForm(
    () => ({
      ...(!email.trim() && { email: 'Enter your LGU email address.' }),
      ...(!roll.trim() && { name: 'Enter your roll number.' }),
    }),
    async () => {
      const { ticket, username } = await askForCode('signup', { username: roll, email });
      onSent({ purpose: 'signup', ticket, username, email: email.trim(), time: Date.now() });
    },
  );

  return (
    <form className={classes.form} onSubmit={submit} noValidate>
      <Field
        label="LGU email address"
        description="We send a code to it. Ends in lgu.edu.pk"
        icon={<IconMailFilled size={20} aria-hidden />}
        type="email"
        name="email"
        autoComplete="email"
        autoFocus
        maxLength={200}
        value={email}
        error={errors.email}
        onChange={(event) => setEmail(event.currentTarget.value)}
      />
      <Field
        label="Roll number"
        description="Your username, such as Fa-23/BSCS/085"
        icon={<IconUserFilled size={20} aria-hidden />}
        name="username"
        autoComplete="username"
        maxLength={60}
        value={roll}
        error={errors.name}
        onChange={(event) => setRoll(event.currentTarget.value)}
      />
      <Problem text={errors.all} />
      <Button type="submit" classNames={{ root: classes.submit }} loading={busy}>Send code</Button>
    </form>
  );
}

export function ForgotForm({ onSent }: { onSent: (code: SentCode) => void }) {
  const [name, setName] = useState('');
  const { errors, busy, submit } = useForm(
    () => (name.trim() ? {} : { name: 'Enter your roll number or email address.' }),
    async () => {
      const { ticket, username } = await askForCode('reset', { username: name });
      onSent({ purpose: 'reset', ticket, username, time: Date.now() });
    },
  );

  return (
    <form className={classes.form} onSubmit={submit} noValidate>
      <p className={classes.hint}>
        We send a code to your email address. With it, you can choose a new password.
      </p>
      <Field
        label="Roll number or email"
        icon={<IconUserFilled size={20} aria-hidden />}
        name="username"
        autoComplete="username"
        autoFocus
        maxLength={200}
        value={name}
        error={errors.name}
        onChange={(event) => setName(event.currentTarget.value)}
      />
      <Problem text={errors.all} />
      <Button type="submit" classNames={{ root: classes.submit }} loading={busy}>Send code</Button>
    </form>
  );
}

/** Seconds until another code can be asked for. */
function useWait(time: number) {
  const left = () => Math.max(0, Math.ceil(PAUSE - (Date.now() - time) / 1000));
  const [, setTick] = useState(0);
  const wait = left();
  useEffect(() => {
    if (wait === 0) return;
    const timer = setTimeout(() => setTick((tick) => tick + 1), 1000);
    return () => clearTimeout(timer);
  });
  return wait;
}

/** The last step of signing up, and of choosing a new password. */
export function CodeForm({ sent, onSent, onDone }: {
  sent: SentCode;
  onSent: (code: SentCode) => void;
  onDone: () => void;
}) {
  const { purpose, ticket, username, email, time } = sent;
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const wait = useWait(time);
  const { errors, busy, run, submit } = useForm(
    () => ({
      ...(code.length < CODE_LENGTH && { code: `Enter the ${CODE_LENGTH} digits of the code.` }),
      ...(password.length < MIN_PASSWORD && {
        password: `Use at least ${MIN_PASSWORD} characters.`,
      }),
    }),
    async () => {
      const user = await confirmCode(purpose, { ticket, code, password });
      onDone();
      await start(user);
    },
  );

  const again = () =>
    run(async () => {
      const answer = await askForCode(purpose, { username, email });
      setCode('');
      onSent({ ...sent, ticket: answer.ticket, time: Date.now() });
    });

  return (
    <form className={classes.form} onSubmit={submit} noValidate>
      <p className={classes.hint} role="status">
        We sent a code to {email ? <strong>{email}</strong> : (
          <>the email address of <strong className={classes.roll}>{username}</strong></>
        )}. It is valid for 10 minutes. If you cannot find the email, look in the spam folder.
      </p>
      {/* So that the browser saves the new password for the right name. */}
      <input type="text" name="username" autoComplete="username" value={username} readOnly hidden />
      <Field
        label="Code from the email"
        icon={<IconKeyFilled size={20} aria-hidden />}
        name="code"
        inputMode="numeric"
        autoComplete="one-time-code"
        autoFocus
        value={code}
        error={errors.code}
        onChange={(event) =>
          setCode(event.currentTarget.value.replace(/\D/g, '').slice(0, CODE_LENGTH))
        }
      />
      <PasswordField
        label={purpose === 'signup' ? 'Choose a password' : 'New password'}
        description={`At least ${MIN_PASSWORD} characters`}
        autoComplete="new-password"
        value={password}
        error={errors.password}
        onChange={(event) => setPassword(event.currentTarget.value)}
      />
      <Problem text={errors.all} />
      <Button type="submit" classNames={{ root: classes.submit }} loading={busy}>
        {purpose === 'signup' ? 'Create account' : 'Save password'}
      </Button>
      <UnstyledButton
        className={classes.again}
        disabled={wait > 0 || busy}
        onClick={() => void again()}
      >
        {wait > 0 ? `Send a new code in ${wait} s` : 'Send a new code'}
      </UnstyledButton>
    </form>
  );
}
