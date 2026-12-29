/** Files as a person hands them over: chosen, a whole folder, or dropped. */
import { getDroppedFiles } from '@uppy/core/utils';
import type { UploadFile } from '#lib/api/types.js';

export interface Chosen {
  file: File;
  /** Its name with the folders it was chosen with. */
  path: string;
}

/** What systems put beside the files: nobody chose those. */
const isLitter = (path: string) =>
  path.split('/').some((part) => part.startsWith('.') || part === '__MACOSX') ||
  /(^|\/)(thumbs\.db|desktop\.ini)$/i.test(path);

type Dropped = File & { relativePath?: string | null };

const chosen = (files: Iterable<Dropped>, pathOf: (file: Dropped) => string | null | undefined) =>
  [...files]
    .map((file) => ({ file, path: (pathOf(file) || file.name).replace(/^\/+/, '') }))
    .filter(({ path }) => !isLitter(path));

export const fromInput = (files: FileList | null): Chosen[] =>
  chosen(files ?? [], (file) => file.webkitRelativePath);

export async function fromDrop(data: DataTransfer): Promise<Chosen[]> {
  return chosen(await getDroppedFiles(data), (file) => file.relativePath);
}

/** The folder that holds all of them, or nothing. */
function commonFolder(files: Chosen[]): string {
  const [first, ...rest] = files.map(({ path }) => path.split('/').slice(0, -1)[0] ?? '');
  return rest.every((folder) => folder === first) ? (first ?? '') : '';
}

/** What the list calls them: the folder, the one file, or when it was, by the clock of the one who looks. */
export const nameOf = (files: Chosen[], now = new Date()): string =>
  (
    commonFolder(files) ||
    (files.length === 1 && files[0].file.name) ||
    now.toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })
  ).slice(0, 120);

/** Tells a file that is chosen a second time: a browser does not let a page open it again by itself. */
export const signOf = ({ file, path }: Chosen): string =>
  `${file.size}/${file.lastModified}/${path}`;
export const bySign = (files: UploadFile[]): Map<string, UploadFile> =>
  new Map(files.map((file) => [`${file.bytes}/${file.modified_ms}/${file.name}`, file]));
