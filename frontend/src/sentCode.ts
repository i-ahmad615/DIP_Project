import type { SignInPage } from './address';
import type { CodePurpose } from './api/client';

/** A code that is on its way by email. */
export interface SentCode {
  purpose: CodePurpose;
  ticket: string;
  email: string;
  /** Only when somebody signs up. */
  name?: string;
  time: number;
}

/** The code is valid for ten minutes. */
const LIFETIME = 10 * 60 * 1000;
const STORAGE = 'sent-code';

/** Where somebody asks for a code. Afterwards, the form for the code is in the same place. */
export const pageOf = ({ purpose }: SentCode): SignInPage =>
  purpose === 'signup' ? 'signup' : 'forgot';

/**
 * Phones often load the page again after somebody looked at the email in another app.
 * This remembers that a code was sent. It does not contain the code or a password.
 */
export function readSent(): SentCode | null {
  try {
    const sent = JSON.parse(sessionStorage.getItem(STORAGE) ?? 'null') as SentCode | null;
    return sent && Date.now() - sent.time < LIFETIME ? sent : null;
  } catch {
    return null;
  }
}

export function keepSent(code: SentCode | null) {
  if (code) sessionStorage.setItem(STORAGE, JSON.stringify(code));
  else sessionStorage.removeItem(STORAGE);
}
