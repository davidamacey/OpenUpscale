<!-- Photos from a mounted folder: one, several, or whole folders. -->
<script lang="ts">
  import { untrack } from 'svelte';
  import FolderPath from '../media/FolderPath.svelte';
  import EmptyState from '../ui/EmptyState.svelte';
  import ErrorState from '../ui/ErrorState.svelte';
  import Skeleton from '../ui/Skeleton.svelte';
  import PhotoTile from './PhotoTile.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { PagedList } from '#lib/pagedList.svelte.js';
  import { photoWork as work } from '#lib/stores/photoWork.svelte.js';
  import type { MediaEntry } from '#lib/api/types.js';

  let {
    roots,
    extensions,
    base = null,
  }: {
    roots: string[];
    extensions: string[];
    /** Only this folder, such as an upload. */
    base?: { path: string; name: string } | null;
  } = $props();

  /** Files of this folder that are not photos. */
  let others = $state(0);
  let error = $state('');
  const list = new PagedList<MediaEntry>(
    async (cursor) => {
      const page = await api.browsePhotos(work.root, work.path, cursor);
      others = page.others;
      return page;
    },
    (entry) => entry.path
  );
  const name = $derived(
    (work.path === base?.path && base.name) || work.path.split('/').at(-1) || work.root
  );
  const here = $derived<MediaEntry>({
    name,
    path: work.path,
    is_dir: true,
    size_bytes: 0,
    thumb_url: null,
    title: null,
    subtitle: null,
    summary: null,
    poster: false,
  });
  const whole = $derived(work.has({ root: work.root, entry: here }));
  const covered = $derived(work.covers(work.root, work.path));
  const left = $derived(
    others
      ? `${others} ${others === 1 ? 'file here is not a photo' : 'files here are not photos'}`
      : ''
  );

  async function load(ask: () => Promise<void>) {
    error = '';
    try {
      await ask();
    } catch (err) {
      error = errorText(err);
    }
  }

  function open(path: string) {
    work.path = path;
  }

  $effect(() => {
    void [work.root, work.path];
    untrack(() => {
      list.items = [];
      void load(list.restart);
    });
  });
</script>

<div class="flex flex-wrap items-center gap-1">
  <FolderPath {roots} bind:root={work.root} path={work.path} {base} onopen={open} />
  {#if list.items.length && (whole || !covered)}
    <button
      type="button"
      class="btn-sm ml-auto"
      aria-pressed={whole}
      onclick={() => work.toggle({ root: work.root, entry: here })}
    >
      {whole ? 'Do not choose this folder' : 'Choose this whole folder'}
    </button>
  {/if}
</div>
{#if covered}
  <p class="text-body text-accent-text" role="status">
    All photos of this folder are chosen, with those in its folders. Press one to see its options.
  </p>
{/if}

<ul class="grid grid-cols-[repeat(auto-fill,minmax(7.5rem,1fr))] items-start gap-2">
  {#each list.items as entry (entry.path)}
    <li class="min-w-0">
      <PhotoTile
        {entry}
        chosen={work.has({ root: work.root, entry })}
        covered={work.covers(work.root, entry.path)}
        looked={work.looked?.root === work.root && work.looked.entry.path === entry.path}
        onpick={() => work.toggle({ root: work.root, entry })}
        onopen={() => open(entry.path)}
      />
    </li>
  {/each}
</ul>
{#if error}
  <ErrorState message={error} onretry={() => load(list.more)} />
{:else if list.loading}
  <Skeleton count={list.items.length ? 1 : 3} />
{:else if list.cursor}
  <button type="button" class="btn" onclick={() => load(list.more)}>Load more</button>
{:else if !list.items.length}
  <EmptyState
    icon="image"
    title="No photos here"
    description={[left, `Photos are ${extensions.join(', ')}`].filter(Boolean).join('. ') + '.'}
  />
{/if}
{#if left && list.items.length}<p class="text-meta text-fg-3">{left}.</p>{/if}
