import { ActionIcon, CopyButton } from '@mantine/core';
import {
  IconBrandGithub, IconBrandLinkedin, IconCheck, IconCopy, IconMail, IconWorld,
} from '@tabler/icons-react';
import type { ReactNode } from 'react';
import { ADMIN } from '../project';
import classes from './ContactList.module.css';

export interface Contact {
  label: string;
  icon: ReactNode;
  href: string;
  text: string;
}

const short = (address: string) => address.replace(/^https:\/\/(www\.)?|\/$/g, '');

export const EMAIL: Contact = {
  label: 'Email',
  icon: <IconMail size={22} />,
  href: `mailto:${ADMIN.email}`,
  text: ADMIN.email,
};

export const PROFILES: Contact[] = [
  {
    label: 'Portfolio',
    icon: <IconWorld size={22} />,
    href: ADMIN.portfolio,
    text: short(ADMIN.portfolio),
  },
  {
    label: 'LinkedIn',
    icon: <IconBrandLinkedin size={22} />,
    href: ADMIN.linkedin,
    text: short(ADMIN.linkedin),
  },
  {
    label: 'GitHub',
    icon: <IconBrandGithub size={22} />,
    href: ADMIN.github,
    text: short(ADMIN.github),
  },
];

function CopyEmail() {
  return (
    <CopyButton value={ADMIN.email} timeout={2000}>
      {({ copied, copy }) => (
        <ActionIcon
          className={classes.copy}
          size={32}
          aria-label={copied ? 'Email address copied' : 'Copy email address'}
          onClick={copy}
        >
          {copied ? <IconCheck size={18} /> : <IconCopy size={18} />}
        </ActionIcon>
      )}
    </CopyButton>
  );
}

/** Ways to reach somebody, one below the other. */
export function ContactList({ contacts }: { contacts: Contact[] }) {
  return (
    <dl className={classes.contacts}>
      {contacts.map(({ label, icon, href, text }) => (
        <div key={label}>
          <dt>
            {icon}
            {label}
          </dt>
          <dd>
            <a
              href={href}
              {...(href.startsWith('https:') && { target: '_blank', rel: 'noreferrer' })}
            >
              {text}
            </a>
            {label === 'Email' && <CopyEmail />}
          </dd>
        </div>
      ))}
    </dl>
  );
}
