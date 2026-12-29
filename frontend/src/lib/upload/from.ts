/** Where the files of step 1 come from. */
export type From = 'upload' | 'folder';

export const FROM: { value: From; label: string }[] = [
  { value: 'upload', label: 'Upload' },
  { value: 'folder', label: 'Folder' },
];

/** The name of the uploads among the media folders. */
export const UPLOADS = 'uploads';
