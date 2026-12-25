import { Button } from '@mantine/core';
import { useEffect, useState } from 'react';
import { openPage, titleOf, useAddress, type SignInPage } from '../address';
import { currentSession } from '../api/client';
import { loadApplication } from '../loadApplication';
import { keepSent, pageOf, readSent, type SentCode } from '../sentCode';
import { useSession } from '../session';
import { CoverCard } from './CoverCard';
import cover from './CoverCard.module.css';
import { LinkLine } from './LinkLine';
import { AboutUs, ContactAdmin } from './SignInDialogs';
import { CodeForm, ForgotForm, LoginForm, SignUpForm } from './SignInForms';
import classes from './SignIn.module.css';

/** The login card, in front of a photo that shows what the project does. */
export function SignIn() {
  const { hasAccounts, hasEmails, maintenance } = useSession();
  const page = useAddress((state) => state.page);
  const [sent, setSent] = useState(readSent);
  const [moved, setMoved] = useState(false);
  const [dialog, setDialog] = useState<'about' | 'contact' | null>(null);
  const close = () => setDialog(null);
  const contact = () => setDialog('contact');
  const canSignUp = hasAccounts && hasEmails && !maintenance;
  const step =
    sent && page === pageOf(sent) ? 'code'
    : page === 'forgot' || (page === 'signup' && canSignUp) ? page
    : 'login';

  // Also wakes the server up while the person is still typing.
  useEffect(() => {
    currentSession().then(
      (session) =>
        useSession.setState({
          hasAccounts: session.accounts,
          hasEmails: session.emails,
          maintenance: session.maintenance,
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

  function remember(code: SentCode | null) {
    setSent(code);
    keepSent(code);
  }

  function go(to: SignInPage) {
    setMoved(true);
    remember(null);
    // The page that somebody asked for stays the same.
    openPage(to, { next: useAddress.getState().next });
  }

  return (
    <>
      <CoverCard>
        <h1>{step === 'code' ? 'Check your email' : titleOf(step)}</h1>

        {step === 'login' && (
          <>
            <LoginForm autoFocus={moved} onForgot={() => go('forgot')} />
            {canSignUp && (
              <LinkLine
                text="No account yet?"
                action="Sign up"
                page="signup"
                onClick={() => go('signup')}
              />
            )}
          </>
        )}
        {step === 'signup' && (
          <>
            <SignUpForm onSent={remember} />
            <LinkLine
              text="Already have an account?"
              action="Login"
              page="login"
              onClick={() => go('login')}
            />
          </>
        )}
        {step === 'forgot' && (
          <>
            {hasEmails ? (
              <>
                <ForgotForm onSent={remember} />
                <LinkLine
                  text="No access to your email?"
                  action="Contact admin"
                  onClick={contact}
                />
              </>
            ) : (
              <div className={classes.form}>
                <p className={classes.hint}>The admin can set a new password for you.</p>
                <Button classNames={{ root: cover.submit }} onClick={contact}>
                  Contact admin
                </Button>
              </div>
            )}
            <LinkLine action="Back to login" page="login" onClick={() => go('login')} />
          </>
        )}
        {step === 'code' && sent && (
          <>
            <CodeForm sent={sent} onSent={remember} onDone={() => keepSent(null)} />
            {sent.purpose === 'reset' && (
              <LinkLine text="No email from us?" action="Contact admin" onClick={contact} />
            )}
            <LinkLine action="Back to login" page="login" onClick={() => go('login')} />
          </>
        )}

        <LinkLine
          text="Who made this project?"
          action="About us"
          onClick={() => setDialog('about')}
        />
      </CoverCard>
      <AboutUs opened={dialog === 'about'} onClose={close} />
      <ContactAdmin opened={dialog === 'contact'} onClose={close} />
    </>
  );
}
