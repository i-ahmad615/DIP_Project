import { useState, type ComponentProps } from 'react';
import { localView, restoreView, viewUrl } from '../api/client';

interface Props extends Omit<ComponentProps<'img'>, 'src' | 'onError'> {
  imageId: string;
  /** Longest side of a light preview. Without it, the pixels are exact. */
  size?: number;
  /** The image is gone and cannot be made again. */
  onLost?: () => void;
}

/** A preview kept in the browser, or else an image from the server. */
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

  const src =
    restored.address === address ? restored.url : (localView(imageId, size) ?? address);
  return <img {...props} src={src} alt={alt} onError={restore} />;
}
