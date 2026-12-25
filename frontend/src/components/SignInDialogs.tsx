import { ActionIcon, CopyButton, Modal, type ModalProps } from '@mantine/core';
import {
  IconBrandGithub, IconBrandLinkedin, IconBrandWhatsapp, IconCheck, IconCopy, IconMail, IconPhone,
  IconWorld,
} from '@tabler/icons-react';
import type { ReactNode } from 'react';
import { ADMIN, INSTRUCTORS, MEMBERS, PROJECT } from '../project';
import classes from './SignInDialogs.module.css';

interface DialogProps {
  opened: boolean;
  onClose: () => void;
}

function GlassModal(props: DialogProps & Pick<ModalProps, 'title' | 'children'>) {
  return (
    <Modal
      {...props}
      centered
      size={480}
      classNames={{
        content: classes.content,
        header: classes.header,
        title: classes.title,
        close: classes.close,
        body: classes.body,
      }}
      overlayProps={{ backgroundOpacity: 0.55, blur: 3 }}
      closeButtonProps={{ 'aria-label': 'Close', iconSize: 22 }}
      attributes={{ header: { role: 'presentation' } }}
    />
  );
}

/** The people behind the project. */
export function AboutUs(props: DialogProps) {
  return (
    <GlassModal {...props} title="About us">
      <p>
        We are students of {PROJECT.university}, {PROJECT.department}. We made this system as our
        term project for the course {PROJECT.course} ({PROJECT.class}).
      </p>
      <h3>Group members</h3>
      <table>
        <tbody>
          {MEMBERS.map(({ name, roll }) => (
            <tr key={roll}>
              <th scope="row">{name}</th>
              <td className="tabular">{roll}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h3>Instructors</h3>
      <table>
        <tbody>
          {INSTRUCTORS.map(({ name, part }) => (
            <tr key={name}>
              <th scope="row">{name}</th>
              <td>{part}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </GlassModal>
  );
}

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

const digits = ADMIN.phone.replace(/\D/g, '');
const message = `Hi, I forgot my password for the ${PROJECT.title}. My LGU email address is `;
const short = (address: string) => address.replace(/^https:\/\/(www\.)?|\/$/g, '');

const CONTACTS: { label: string; icon: ReactNode; href: string; text: string }[] = [
  {
    label: 'Email',
    icon: <IconMail size={22} />,
    href: `mailto:${ADMIN.email}?subject=${encodeURIComponent('Forgot password')}&body=${encodeURIComponent(message)}`,
    text: ADMIN.email,
  },
  { label: 'Phone', icon: <IconPhone size={22} />, href: `tel:+${digits}`, text: ADMIN.phone },
  {
    label: 'WhatsApp',
    icon: <IconBrandWhatsapp size={22} />,
    href: `https://wa.me/${digits}?text=${encodeURIComponent(message)}`,
    text: 'Send a message',
  },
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

/** For people who forgot their password. */
export function ContactAdmin(props: DialogProps) {
  return (
    <GlassModal {...props} title="Contact admin">
      <p>
        Send your LGU email address to <strong>{ADMIN.name}</strong>, who can set a new password
        for you.
      </p>
      <dl className={classes.contacts}>
        {CONTACTS.map(({ label, icon, href, text }) => (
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
    </GlassModal>
  );
}
