import type { Picked } from '#lib/stores/photoWork.svelte.js';

/** A job names its source as "folder/path"; the first part is the media folder. */
export function photoSource(source: string): Picked {
  const cut = source.indexOf('/');
  const [root, path] = [source.slice(0, cut), source.slice(cut + 1)];
  return {
    root,
    entry: {
      name: path.split('/').at(-1) ?? path,
      path,
      is_dir: false,
      size_bytes: 0,
      thumb_url: `/api/media/thumb?${new URLSearchParams({ root, path })}`,
      title: null,
      subtitle: null,
      summary: null,
      poster: false,
    },
  };
}
