import type { MouseEvent } from 'react';
import { create } from 'zustand';

/**
 * Every page has its own address, so that the Back button, bookmarks, and links work.
 * The server has the same list, see PAGES in backend/app/main.py.
 */
const PAGES = {
  workspace: { path: '/', title: 'Workspace' },
  explain: { path: '/how-it-works', title: 'How it works' },
  compare: { path: '/compare', title: 'Compare' },
  about: { path: '/about', title: 'About' },
  users: { path: '/users', title: 'Users' },
  activity: { path: '/activity', title: 'Activity' },
  profile: { path: '/profile', title: 'My profile' },
  login: { path: '/login', title: 'Login' },
  signup: { path: '/register', title: 'Register' },
  forgot: { path: '/forgot-password', title: 'Forgot password' },
} as const;

export type Page = keyof typeof PAGES;
/** Pages for people who are not logged in. */
export type SignInPage = Extract<Page, 'login' | 'signup' | 'forgot'>;
export type View = Exclude<Page, SignInPage>;

export const isSignInPage = (page: Page): page is SignInPage =>
  page === 'login' || page === 'signup' || page === 'forgot';

export const titleOf = (page: Page) => PAGES[page].title;

interface Address {
  /** Null when there is no page at the address. */
  page: Page | null;
  /** The page somebody asked for, while they have to log in first. */
  next: View | null;
}

function readAddress(): Address {
  const path = location.pathname.replace(/\/+$/, '').replace(/^\/index\.html$/, '') || '/';
  const page = (Object.keys(PAGES) as Page[]).find((name) => PAGES[name].path === path) ?? null;
  const next = (history.state as Partial<Address> | null)?.next;
  return { page, next: next && next in PAGES ? next : null };
}

export const useAddress = create<Address>(readAddress);

interface Options {
  /** Without a new step for the Back button. */
  replace?: boolean;
  next?: View | null;
}

/** Show another page, under its own address. */
export function openPage(page: Page, { replace = false, next = null }: Options = {}) {
  if (page === useAddress.getState().page) return;
  const change = replace ? history.replaceState : history.pushState;
  change.call(history, { next }, '', PAGES[page].path);
  useAddress.setState({ page, next });
  if (!replace) window.scrollTo(0, 0);
}

/** For a link that opens a page without loading everything again. */
export const linkTo = (page: Page, open: () => void = () => openPage(page)) => ({
  href: PAGES[page].path,
  onClick: (event: MouseEvent) => {
    // The browser itself opens new tabs and windows.
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    open();
  },
});

window.addEventListener('popstate', () => useAddress.setState(readAddress()));
