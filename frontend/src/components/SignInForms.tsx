import {
  ActionIcon, Button, Checkbox, TextInput, UnstyledButton, type TextInputProps,
} from '@mantine/core';
import {
  IconEye, IconEyeOff, IconKeyFilled, IconLockFilled, IconMailFilled, IconUserFilled,
} from '@tabler/icons-react';
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { linkTo } from '../address';
import { askForCode, confirmCode, signIn } from '../api/client';
import { loadApplication } from '../loadApplication';
import { PASSWORD_RULE, problemWith } from '../passwords';
import { percent } from '../progress';
import { proveHuman, type Proof } from '../robot';
import type { SentCode } from '../sentCode';
import { beginSession, useSession, type Person } from '../session';
import { useStore } from '../store';
import cover from './CoverCard.module.css';
import classes from './SignIn.module.css';

const CODE_LENGTH = 6;
/** Seconds until another code can be asked for. */
const PAUSE = 60;

type Errors = Partial<
  Record<'name' | 'email' | 'code' | 'password' | 'again' | 'robot' | 'all', string>
>;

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
async function start(person: Person) {
  // Two people with the same name must not see the images of each other.
  const owner = person.id === null ? person.name : `account ${person.id}`;
  await Promise.all([useStore.getState().enter(owner), loadApplication()]);
  beginSession(person);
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

function EmailField(props: Omit<TextInputProps, 'label'>) {
  return (
    <Field
      label="Email address"
      icon={<IconMailFilled size={20} aria-hidden />}
      type="email"
      name="email"
      autoComplete="username"
      maxLength={200}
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
  return <p role="alert" className={classes.error}>{text}</p>;
}

const NO_EMAIL = 'Enter your email address.';

export function LoginForm({ autoFocus, onForgot }: { autoFocus: boolean; onForgot: () => void }) {
  const { hasAccounts, maintenance, notice, idleMinutes } = useSession();
  const [email, setEmail] = useState('');
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const { errors, busy, submit } = useForm(
    () => {
      if (!hasAccounts) return name.trim() ? {} : { name: 'Enter your name.' };
      if (!email.trim()) return { email: NO_EMAIL };
      return password ? {} : { password: 'Enter your password.' };
    },
    async () => {
      const guest = { id: null, name: name.trim(), email: null, admin: false };
      await start(hasAccounts ? await signIn(email, password) : guest);
    },
  );

  return (
    <form className={classes.form} onSubmit={submit} noValidate>
      {notice && !errors.all && (
        <p className={classes.hint} role="status">
          {{
            expired: 'Your session has ended. Log in again to continue.',
            idle: `You were logged out, because nobody used the page for ${idleMinutes} minutes. The images were deleted.`,
            deleted: 'Your account was deleted.',
          }[notice]}
        </p>
      )}
      {maintenance && !errors.all && (
        <p className={classes.hint}>
          The site is under maintenance. Only administrators can log in right now.
        </p>
      )}
      {hasAccounts ? (
        <EmailField
          autoFocus={autoFocus}
          value={email}
          error={errors.email}
          onChange={(event) => setEmail(event.currentTarget.value)}
        />
      ) : (
        <Field
          label="Name"
          icon={<IconUserFilled size={20} aria-hidden />}
          name="name"
          autoComplete="name"
          autoCapitalize="words"
          autoFocus={autoFocus}
          maxLength={60}
          value={name}
          error={errors.name}
          onChange={(event) => setName(event.currentTarget.value)}
        />
      )}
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
        <a className={classes.forgot} {...linkTo('forgot', onForgot)}>Forgot password?</a>
      )}
      <Problem text={errors.all} />
      <Button type="submit" classNames={{ root: cover.submit }} loading={busy}>Login</Button>
    </form>
  );
}

/** The solved puzzle stays valid for ten minutes. */
const PROOF_AGE = 9 * 60 * 1000;

/** The check "I'm not a robot". A tick starts it, and it is ready about a second later. */
function useRobotCheck() {
  const [ticked, setTicked] = useState(false);
  /** The solved part of the puzzle, or null when nothing is going on. */
  const [done, setDone] = useState<number | null>(null);
  const ready = useRef<{ proof: Promise<Proof>; time: number } | null>(null);

  function tick(checked: boolean) {
    setTicked(checked);
    if (!checked || ready.current) return;
    setDone(0);
    const proof = proveHuman(setDone);
    ready.current = { proof, time: Date.now() };
    proof
      .catch(() => {
        ready.current = null;
      })
      .finally(() => setDone(null));
  }

  /** Every request needs a new one. */
  function take(): Promise<Proof> {
    const found = ready.current;
    ready.current = null;
    return found && Date.now() - found.time < PROOF_AGE ? found.proof : proveHuman();
  }

  return { ticked, done, tick, take };
}

function RobotCheck({ check, error }: { check: ReturnType<typeof useRobotCheck>; error?: string }) {
  return (
    <div className={classes.robot}>
      <Checkbox
        size="md"
        label="I’m not a robot"
        classNames={{
          input: classes.box, icon: classes.tick, label: classes.boxLabel, error: classes.error,
        }}
        checked={check.ticked}
        error={error}
        onChange={(event) => check.tick(event.currentTarget.checked)}
      />
      {check.done !== null && (
        <span
          className={classes.checking}
          role="progressbar"
          aria-label="Checking"
          aria-valuenow={Math.floor(check.done * 100)}
        >
          {percent(check.done)}
        </span>
      )}
    </div>
  );
}

const NOT_TICKED = 'Tick this box first.';

export function SignUpForm({ onSent }: { onSent: (code: SentCode) => void }) {
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const check = useRobotCheck();
  const { errors, busy, submit } = useForm(
    () => ({
      ...(!name.trim() && { name: 'Enter your name.' }),
      ...(!email.trim() && { email: NO_EMAIL }),
      ...(!check.ticked && { robot: NOT_TICKED }),
    }),
    async () => {
      const proof = await check.take();
      const { ticket } = await askForCode('signup', { name, email, proof });
      onSent({ purpose: 'signup', ticket, name, email: email.trim(), time: Date.now() });
    },
  );

  return (
    <form className={classes.form} onSubmit={submit} noValidate>
      <Field
        label="Name"
        icon={<IconUserFilled size={20} aria-hidden />}
        name="name"
        autoComplete="name"
        autoCapitalize="words"
        autoFocus
        maxLength={60}
        value={name}
        error={errors.name}
        onChange={(event) => setName(event.currentTarget.value)}
      />
      <EmailField
        description="We will send you a code."
        value={email}
        error={errors.email}
        onChange={(event) => setEmail(event.currentTarget.value)}
      />
      <RobotCheck check={check} error={errors.robot} />
      <Problem text={errors.all} />
      <Button type="submit" classNames={{ root: cover.submit }} loading={busy}>Send code</Button>
    </form>
  );
}

export function ForgotForm({ onSent }: { onSent: (code: SentCode) => void }) {
  const [email, setEmail] = useState('');
  const check = useRobotCheck();
  const { errors, busy, submit } = useForm(
    () => ({
      ...(!email.trim() && { email: NO_EMAIL }),
      ...(!check.ticked && { robot: NOT_TICKED }),
    }),
    async () => {
      const proof = await check.take();
      const { ticket } = await askForCode('reset', { email, proof });
      onSent({ purpose: 'reset', ticket, email: email.trim(), time: Date.now() });
    },
  );

  return (
    <form className={classes.form} onSubmit={submit} noValidate>
      <p className={classes.hint}>
        We send a code to your email address. With it, you can choose a new password.
      </p>
      <EmailField
        autoFocus
        value={email}
        error={errors.email}
        onChange={(event) => setEmail(event.currentTarget.value)}
      />
      <RobotCheck check={check} error={errors.robot} />
      <Problem text={errors.all} />
      <Button type="submit" classNames={{ root: cover.submit }} loading={busy}>Send code</Button>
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
  const { purpose, ticket, name, email, time } = sent;
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const [again, setAgain] = useState('');
  const wait = useWait(time);
  const { errors, busy, run, submit } = useForm(
    () => {
      const problem = problemWith(password, again);
      return {
        ...(code.length < CODE_LENGTH && { code: `Enter the ${CODE_LENGTH} digits of the code.` }),
        ...(problem && { [problem.field]: problem.text }),
      };
    },
    async () => {
      const user = await confirmCode(purpose, { ticket, code, password });
      onDone();
      await start(user);
    },
  );

  const sendAgain = () =>
    run(async () => {
      const proof = await proveHuman();
      const answer = await askForCode(purpose, { name, email, proof });
      setCode('');
      onSent({ ...sent, ticket: answer.ticket, time: Date.now() });
    });

  return (
    <form className={classes.form} onSubmit={submit} noValidate>
      <p className={classes.hint} role="status">
        {purpose === 'signup' ? (
          <>We sent a code to <strong>{email}</strong>.</>
        ) : (
          <>If there is an account for <strong>{email}</strong>, we sent a code to this address.</>
        )}{' '}
        It is valid for 10 minutes. If you cannot find the email, look in the spam folder.
      </p>
      {/* So that the browser saves the new password for the right account. */}
      <input type="email" name="email" autoComplete="username" value={email} readOnly hidden />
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
        description={PASSWORD_RULE}
        autoComplete="new-password"
        value={password}
        error={errors.password}
        onChange={(event) => setPassword(event.currentTarget.value)}
      />
      <PasswordField
        label="Confirm password"
        name="confirm-password"
        autoComplete="new-password"
        value={again}
        error={errors.again}
        onChange={(event) => setAgain(event.currentTarget.value)}
      />
      <Problem text={errors.all} />
      <Button type="submit" classNames={{ root: cover.submit }} loading={busy}>
        {purpose === 'signup' ? 'Create account' : 'Save password'}
      </Button>
      <UnstyledButton
        className={classes.again}
        disabled={wait > 0 || busy}
        onClick={() => void sendAgain()}
      >
        {wait > 0 ? `Send a new code in ${wait} s` : 'Send a new code'}
      </UnstyledButton>
    </form>
  );
}
