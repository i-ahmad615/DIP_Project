import { Dropzone, IMAGE_MIME_TYPE } from '@mantine/dropzone';
import { IconPhotoUp } from '@tabler/icons-react';
import { sampleUrl } from '../api/client';
import { useStore } from '../store';
import classes from './EmptyState.module.css';
import { UploadButton } from './UploadButton';

export const DROP_TYPES = [...IMAGE_MIME_TYPE, 'image/bmp', 'image/tiff'];

export function EmptyState() {
  const samples = useStore((state) => state.samples);
  const uploading = useStore((state) => state.uploading);
  const upload = useStore((state) => state.upload);
  const limit = useStore((state) => state.uploadLimit);
  const openSample = useStore((state) => state.openSample);

  return (
    <div className={classes.empty}>
      <Dropzone
        className={classes.drop}
        accept={DROP_TYPES}
        loading={uploading}
        activateOnClick={false}
        enablePointerEvents
        onDrop={(files) => void upload(files)}
      >
        <IconPhotoUp size={36} stroke={1.4} color="var(--accent)" aria-hidden />
        <h2>Start with an image</h2>
        <p className="muted">
          Drop a photo here or choose a file. JPG, PNG, BMP, TIFF, and WebP, up to 40 MB.
          {limit !== null &&
            ` Files over ${Math.floor(limit / 1_000_000)} MB are uploaded as a smaller JPG copy.`}
        </p>
        <UploadButton />
      </Dropzone>
      <h3 className={classes.or}>Or try a sample</h3>
      <div className={classes.samples}>
        {samples.map((sample) => (
          <button
            key={sample.id}
            type="button"
            className={classes.sample}
            disabled={uploading}
            onClick={() => void openSample(sample.id)}
          >
            <img src={sampleUrl(sample.id)} alt="" />
            <span>{sample.name}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
