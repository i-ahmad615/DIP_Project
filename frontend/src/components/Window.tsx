import { Modal, type ModalProps } from '@mantine/core';
import classes from './Window.module.css';

/** A small window in front of the page, in the same glass as the rest. */
export function Window(props: ModalProps) {
  return (
    <Modal
      centered
      classNames={{ content: 'glass-window', header: classes.header, title: classes.title }}
      overlayProps={{ color: '#3a1c0c', backgroundOpacity: 0.2, blur: 3 }}
      closeButtonProps={{ 'aria-label': 'Close' }}
      attributes={{ header: { role: 'presentation' } }}
      {...props}
    />
  );
}
