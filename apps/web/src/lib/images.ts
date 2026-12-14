/** Preparing pictures for chat: check the type, shrink big ones, and re-encode (which also drops EXIF data). */

export const MAX_IMAGES = 4;
const MAX_EDGE = 1568;
const KEEP_PNG_BELOW_BYTES = 1_500_000;
const ACCEPTED = new Set(["image/png", "image/jpeg", "image/webp", "image/gif"]);

export interface ImageAttachment {
  id: string;
  name: string;
  mimeType: string;
  sizeBytes: number;
  dataBase64: string;
  /** A data URL for showing the picture before the server has it. */
  previewUrl: string;
}

/** The shape the API takes for one image. */
export interface ImagePayload {
  name: string;
  mime_type: string;
  data_base64: string;
}

export function isImageFile(file: File): boolean {
  return ACCEPTED.has(file.type);
}

export function toPayload(images: ImageAttachment[]): ImagePayload[] {
  return images.map((image) => ({ name: image.name, mime_type: image.mimeType, data_base64: image.dataBase64 }));
}

function readAsDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error("Could not read the image."));
    reader.readAsDataURL(blob);
  });
}

function toBlob(canvas: HTMLCanvasElement, type: string, quality?: number): Promise<Blob | null> {
  return new Promise((resolve) => canvas.toBlob(resolve, type, quality));
}

async function decode(file: File): Promise<{ source: CanvasImageSource; width: number; height: number; release: () => void }> {
  if (typeof createImageBitmap === "function") {
    try {
      const bitmap = await createImageBitmap(file);
      return { source: bitmap, width: bitmap.width, height: bitmap.height, release: () => bitmap.close() };
    } catch {
      // Fall through to the <img> route.
    }
  }
  const url = URL.createObjectURL(file);
  const image = new Image();
  await new Promise<void>((resolve, reject) => {
    image.onload = () => resolve();
    image.onerror = () => reject(new Error(`"${file.name}" is not a picture this browser can read.`));
    image.src = url;
  });
  return {
    source: image,
    width: image.naturalWidth,
    height: image.naturalHeight,
    release: () => URL.revokeObjectURL(url),
  };
}

/** Shrinks to at most 1568 px on the long edge and re-encodes as PNG (small) or JPEG. */
export async function prepareImage(file: File): Promise<ImageAttachment> {
  if (!isImageFile(file)) throw new Error(`"${file.name}" is not a supported image. Use PNG, JPEG, WebP or GIF.`);
  const decoded = await decode(file);
  try {
    if (!decoded.width || !decoded.height) throw new Error(`"${file.name}" has no picture in it.`);
    const scale = Math.min(1, MAX_EDGE / Math.max(decoded.width, decoded.height));
    const width = Math.max(1, Math.round(decoded.width * scale));
    const height = Math.max(1, Math.round(decoded.height * scale));
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d");
    if (!context) throw new Error("This browser cannot process images.");
    context.drawImage(decoded.source, 0, 0, width, height);
    let blob = await toBlob(canvas, "image/png");
    if (!blob || blob.size > KEEP_PNG_BELOW_BYTES) {
      // Photos and large screenshots: JPEG is far smaller. Flatten transparency onto white first.
      context.globalCompositeOperation = "destination-over";
      context.fillStyle = "#ffffff";
      context.fillRect(0, 0, width, height);
      blob = await toBlob(canvas, "image/jpeg", 0.85);
    }
    if (!blob) throw new Error(`Could not process "${file.name}".`);
    const previewUrl = await readAsDataUrl(blob);
    const dataBase64 = previewUrl.slice(previewUrl.indexOf(",") + 1);
    const extension = blob.type === "image/png" ? "png" : "jpg";
    const base = (file.name || "image").replace(/\.[^.]+$/, "") || "image";
    return {
      id: `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`,
      name: `${base}.${extension}`,
      mimeType: blob.type,
      sizeBytes: blob.size,
      dataBase64,
      previewUrl,
    };
  } finally {
    decoded.release();
  }
}
