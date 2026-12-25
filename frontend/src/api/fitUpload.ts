import { RefusedError } from './errors';

/** Safari refuses larger canvases. */
const MAX_CANVAS_PIXELS = 16_000_000;

/** Makes a JPG copy that fits the limit, in full size if possible. */
export async function fitUpload(file: File, limit: number): Promise<File> {
  let bitmap: ImageBitmap;
  try {
    bitmap = await createImageBitmap(file);
  } catch {
    const megabytes = Math.floor(limit / 1_000_000);
    throw new RefusedError(
      `Files of this type can be up to ${megabytes} MB here. Save it as JPG and try again.`,
    );
  }

  const canvas = document.createElement('canvas');
  const context = canvas.getContext('2d');
  let scale = Math.min(1, Math.sqrt(MAX_CANVAS_PIXELS / (bitmap.width * bitmap.height)));
  for (; context && scale > 0.05; scale *= 0.85) {
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    // JPG has no transparency.
    context.fillStyle = 'white';
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.imageSmoothingQuality = 'high';
    context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const copy = await new Promise<Blob | null>((resolve) => {
      canvas.toBlob(resolve, 'image/jpeg', 0.92);
    });
    if (copy && copy.size <= limit) {
      const name = file.name.replace(/\.[^.]*$/, '');
      return new File([copy], `${name}.jpg`, { type: 'image/jpeg' });
    }
  }
  throw new RefusedError('This image is too large to upload here.');
}
