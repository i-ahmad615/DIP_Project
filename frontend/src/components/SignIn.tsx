import { Button, UnstyledButton } from '@mantine/core';
import { useEffect, useState, type ReactNode } from 'react';
import crest from '../assets/crest.webp';
import { currentSession } from '../api/client';
import { loadApplication } from '../loadApplication';
import { PROJECT } from '../project';
import { useSession } from '../session';
import { CoverPicture } from './CoverPicture';
import { AboutUs, ContactAdmin } from './SignInDialogs';
import { CodeForm, ForgotForm, LoginForm, SignUpForm, type SentCode } from './SignInForms';
import classes from './SignIn.module.css';

type Step = 'login' | 'signup' | 'forgot' | 'code';

const TITLES: Record<Step, string> = {
  login: 'Login',
  signup: 'Sign up',
  forgot: 'Forgot password',
  code: 'Check your email',
};

/** The code is valid for ten minutes. */
const LIFETIME = 10 * 60 * 1000;
const STORAGE = 'image-code';

/**
 * Phones often load the page again after somebody looked at the email in another app.
 * This remembers that a code was sent. It does not contain the code or a password.
 */
function readSent(): SentCode | null {
  try {
    const sent = JSON.parse(sessionStorage.getItem(STORAGE) ?? 'null') as SentCode | null;
    return sent && Date.now() - sent.time < LIFETIME ? sent : null;
  } catch {
    return null;
  }
}

function LinkLine({ text, action, onClick }: {
  text?: ReactNode;
  action: string;
  onClick: () => void;
}) {
  return (
    <p className={classes.line}>
      {text} <UnstyledButton onClick={onClick}>{action}</UnstyledButton>
    </p>
  );
}

/** The login card, in front of a photo that shows what the project does. */
export function SignIn() {
  const { hasAccounts, hasEmails } = useSession();
  const [sent, setSent] = useState(readSent);
  const [step, setStep] = useState<Step>(sent ? 'code' : 'login');
  const [moved, setMoved] = useState(false);
  const [dialog, setDialog] = useState<'about' | 'contact' | null>(null);
  const close = () => setDialog(null);
  const contact = () => setDialog('contact');

  // Also wakes the server up while the person is still typing.
  useEffect(() => {
    currentSession().then(
      (session) =>
        useSession.setState({
          hasAccounts: session.accounts,
          hasEmails: session.emails,
          ...(session.accounts && { idleMinutes: session.idle_minutes }),
        }),
      () => undefined,
    );
  }, []);

  // Gets the rest ready in the meantime, once this page is complete.
  useEffect(() => {
    const load = () => void loadApplication().catch(() => undefined);
    if (document.readyState === 'complete') load();
    else window.addEventListener('load', load, { once: true });
    return () => window.removeEventListener('load', load);
  }, []);

  function go(next: Step) {
    setMoved(true);
    setStep(next);
  }

  function remember(code: SentCode | null) {
    setSent(code);
    if (code) sessionStorage.setItem(STORAGE, JSON.stringify(code));
    else sessionStorage.removeItem(STORAGE);
  }

  function codeSent(code: SentCode) {
    remember(code);
    go('code');
  }

  function cancel() {
    remember(null);
    go('login');
  }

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
          <h1>{TITLES[step]}</h1>

          {step === 'login' && (
            <>
              <LoginForm autoFocus={moved} onForgot={() => go('forgot')} />
              {hasAccounts && hasEmails && (
                <LinkLine
                  text="No account yet?"
                  action="Sign up"
                  onClick={() => go('signup')}
                />
              )}
            </>
          )}
          {step === 'signup' && (
            <>
              <SignUpForm onSent={codeSent} />
              <LinkLine
                text="Already have an account?"
                action="Login"
                onClick={() => go('login')}
              />
            </>
          )}
          {step === 'forgot' && (
            <>
              {hasEmails ? (
                <>
                  <ForgotForm onSent={codeSent} />
                  <LinkLine
                    text="No access to your email?"
                    action="Contact admin"
                    onClick={contact}
                  />
                </>
              ) : (
                <div className={classes.form}>
                  <p className={classes.hint}>The admin can set a new password for you.</p>
                  <Button classNames={{ root: classes.submit }} onClick={contact}>
                    Contact admin
                  </Button>
                </div>
              )}
              <LinkLine action="Back to login" onClick={() => go('login')} />
            </>
          )}
          {step === 'code' && sent && (
            <>
              <CodeForm sent={sent} onSent={remember} onDone={() => sessionStorage.removeItem(STORAGE)} />
              {sent.purpose === 'reset' && (
                <LinkLine text="No email from us?" action="Contact admin" onClick={contact} />
              )}
              <LinkLine action="Back to login" onClick={cancel} />
            </>
          )}

          <LinkLine
            text="Who made this project?"
            action="About us"
            onClick={() => setDialog('about')}
          />
        </div>
      </main>
      <AboutUs opened={dialog === 'about'} onClose={close} />
      <ContactAdmin opened={dialog === 'contact'} onClose={close} />
    </>
  );
}
