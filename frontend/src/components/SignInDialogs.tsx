import { Modal } from '@mantine/core';
import { IconBrandWhatsapp, IconPhone } from '@tabler/icons-react';
import { ADMIN, PROJECT } from '../project';
import { ContactList, EMAIL, PROFILES, type Contact } from './ContactList';
import classes from './SignInDialogs.module.css';

const digits = ADMIN.phone.replace(/\D/g, '');
const message = `Hi, I forgot my password for the ${PROJECT.title}. My email address is `;

const CONTACTS: Contact[] = [
  {
    ...EMAIL,
    href: `${EMAIL.href}?subject=${encodeURIComponent('Forgot password')}&body=${encodeURIComponent(message)}`,
  },
  { label: 'Phone', icon: <IconPhone size={22} />, href: `tel:+${digits}`, text: ADMIN.phone },
  {
    label: 'WhatsApp',
    icon: <IconBrandWhatsapp size={22} />,
    href: `https://wa.me/${digits}?text=${encodeURIComponent(message)}`,
    text: 'Send a message',
  },
  ...PROFILES,
];

/** For people who forgot their password. */
export function ContactAdmin(props: { opened: boolean; onClose: () => void }) {
  return (
    <Modal
      {...props}
      title="Contact admin"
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
    >
      <p>
        Send your email address to <strong>{ADMIN.name}</strong>, who can set a new password
        for you.
      </p>
      <ContactList contacts={CONTACTS} />
    </Modal>
  );
}
