import { IMAGE_MIME_TYPE } from '@mantine/dropzone';
import { sampleUrl } from '../api/client';
import { useStore } from '../store';
import classes from './EmptyState.module.css';
import { UploadButton } from './UploadButton';

export const DROP_TYPES = [...IMAGE_MIME_TYPE, 'image/bmp', 'image/tiff'];

export function EmptyState() {
  const samples = useStore((state) => state.samples);
  const uploading = useStore((state) => state.uploading);
  const limit = useStore((state) => state.uploadLimit);
  const openSample = useStore((state) => state.openSample);

  return (
    <div className={classes.start}>
      <h2>Start with an image</h2>
      <p className={classes.text}>
        Drop a photo anywhere on this page or choose a file. JPG, PNG, BMP, TIFF, and WebP, up to
        40 MB.
        {limit !== null &&
          ` Files over ${Math.floor(limit / 1_000_000)} MB are uploaded as a smaller JPG copy.`}
      </p>
      <UploadButton size="md" />
      <h3>Or open a sample</h3>
      <div className={classes.samples}>
        {samples.map((sample) => (
          <button
            key={sample.id}
            type="button"
            disabled={uploading}
            onClick={() => void openSample(sample.id)}
          >
            <img src={sampleUrl(sample.id)} alt="" />
            {sample.name}
          </button>
        ))}
      </div>
    </div>
  );
}
