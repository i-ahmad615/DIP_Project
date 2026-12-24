import { useState, type ComponentProps } from 'react';
import { restoreView, viewUrl } from '../api/client';

interface Props extends Omit<ComponentProps<'img'>, 'src' | 'onError'> {
  imageId: string;
  /** Longest side in pixels. Without it, the image has all of its pixels. */
  size?: number;
  /** The image is gone and cannot be made again. */
  onLost?: () => void;
}

/** An image from the server, made again if the server no longer has it. */
export function ServerImage({ imageId, size, onLost, alt, ...props }: Props) {
  const address = viewUrl(imageId, size);
  const [restored, setRestored] = useState({ address: '', url: '' });

  function restore() {
    if (restored.address === address) return;
    restoreView(imageId, size).then(
      (url) => setRestored({ address, url }),
      () => onLost?.(),
    );
  }

  const src = restored.address === address ? restored.url : address;
  return <img {...props} src={src} alt={alt} onError={restore} />;
}
