/**
 * Sends files with the tus protocol: in parts, several side by side, and on from where it broke off.
 * The only place that knows Uppy. https://uppy.io/docs/tus/
 */
import Uppy from '@uppy/core';
import Tus from '@uppy/tus';
import type { UploadLimits } from '#lib/api/types.js';
import type { Chosen } from './files';

export interface Listener {
  /** So many bytes of it have arrived. */
  onsent: (key: string, bytes: number) => void;
  /** No answer: it is tried again. */
  onwaiting: (key: string) => void;
  ondone: (key: string) => void;
  /** Refused by the api, with its words; or null when it was tried for a long time. */
  onfailed: (key: string, refused: string | null) => void;
}

export interface Sender {
  /** Gives the key of the file, or null when it is there already. `url`: where the rest of it goes. */
  add: (chosen: Chosen, setId: string, url: string | null) => string | null;
  /** Tries those again that failed. */
  retry: () => void;
  /** Stops it, and takes back what has arrived. */
  remove: (key: string) => void;
}

type Meta = Record<'name' | 'type' | 'path' | 'set' | 'modified' | 'relativePath', string>;
type Body = { xhr: XMLHttpRequest };

/** Growing pauses, then every half minute for an hour. Each part that arrives begins them again. */
const PAUSES_MS = [500, 1000, 3000, 5000, 10_000, 20_000, ...Array<number>(120).fill(30_000)];

function reasonIn(body: string | undefined): string {
  try {
    const { detail } = JSON.parse(body ?? '') as { detail?: unknown };
    if (typeof detail === 'string') return detail;
  } catch {
    // Not from the api.
  }
  return 'it was refused';
}

export function createSender(limits: UploadLimits, listener: Listener): Sender {
  const uppy = new Uppy<Meta, Body>({ autoProceed: true, allowMultipleUploadBatches: true });
  uppy.use(Tus, {
    endpoint: limits.endpoint,
    chunkSize: limits.part_bytes,
    limit: limits.at_once,
    retryDelays: PAUSES_MS,
    allowedMetaFields: ['name', 'type', 'path', 'set', 'modified'],
    // The api knows what has arrived, also after the browser forgot it.
    storeFingerprintForResuming: false,
    onShouldRetry: (error, _attempt, _options, usual) => {
      const again = usual(error);
      if (again) {
        const key = keyOf.get(error.originalRequest?.getURL() ?? '');
        if (key) listener.onwaiting(key);
        else for (const file of uppy.getFiles()) if (isSending(file)) listener.onwaiting(file.id);
      }
      return again;
    },
  });
  type Sent = ReturnType<typeof uppy.getFile>;
  const isSending = ({ progress }: Sent) => progress.uploadStarted && !progress.uploadComplete;
  const keyOf = new Map<string, string>();

  uppy.on('upload-progress', (file, progress) => {
    if (!file) return;
    const url = (file as { tus?: { uploadUrl?: string | null } }).tus?.uploadUrl;
    if (url) keyOf.set(new URL(url, location.href).href, file.id);
    listener.onsent(file.id, progress.bytesUploaded || 0);
  });
  uppy.on('upload-success', (file) => file && listener.ondone(file.id));
  uppy.on('upload-error', (file, _error, response) => {
    if (!file) return;
    const status = response?.status ?? 0;
    const refused = status >= 400 && status < 500 && ![401, 403, 409, 423, 429].includes(status);
    listener.onfailed(file.id, refused ? reasonIn(response?.body?.xhr.responseText) : null);
  });

  return {
    add({ file, path }, setId, url) {
      const meta = {
        name: file.name,
        type: file.type || 'application/octet-stream',
        path,
        set: setId,
        modified: String(file.lastModified),
        relativePath: `${setId}/${path}`,
      };
      try {
        const key = uppy.addFile({ name: meta.name, type: meta.type, data: file, meta });
        if (url) uppy.setFileState(key, { tus: { uploadUrl: url } });
        return key;
      } catch {
        return null;
      }
    },
    retry: () => void uppy.retryAll(),
    remove: (key) => uppy.removeFile(key),
  };
}
