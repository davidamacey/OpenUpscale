<!-- One folder of a media root, or the answer to a search, a page at a time. -->
<script lang="ts">
  import { untrack } from 'svelte';
  import EmptyState from '../ui/EmptyState.svelte';
  import ErrorState from '../ui/ErrorState.svelte';
  import Icon from '../ui/Icon.svelte';
  import MediaCard from './MediaCard.svelte';
  import { errorText } from '#lib/api/client.js';
  import { formatBytes } from '#lib/format.js';
  import { PagedList } from '#lib/pagedList.svelte.js';
  import type { MediaEntry, Page } from '#lib/api/types.js';
  import { cardLine, type MediaView } from '#lib/gallery.js';

  let {
    source,
    empty,
    view,
    selected,
    onopen,
    onselect,
  }: {
    /** Another one is another list. */
    source: (cursor: string | null) => Promise<Page<MediaEntry & { id?: string }>>;
    empty: { title: string; description: string };
    view: MediaView;
    selected: string | null;
    onopen: (path: string) => void;
    onselect: (entry: MediaEntry) => void;
  } = $props();

  // Two folders can hold the same path, so a search result has an ID.
  const key = (entry: MediaEntry & { id?: string }) => entry.id ?? entry.path;
  const list = new PagedList((cursor: string | null) => source(cursor), key);
  let error = $state('');

  const pick = (entry: MediaEntry) => (entry.is_dir ? onopen(entry.path) : onselect(entry));

  async function load(ask: () => Promise<void>) {
    error = '';
    try {
      await ask();
    } catch (err) {
      error = errorText(err);
    }
  }

  $effect(() => {
    void source;
    untrack(() => void load(list.restart));
  });
</script>

{#if view === 'grid'}
  <ul class="grid grid-cols-[repeat(auto-fill,minmax(10rem,1fr))] items-start gap-3">
    {#each list.items as entry (key(entry))}
      <li class="min-w-0">
        <MediaCard {entry} selected={selected === key(entry)} onpick={() => pick(entry)} />
      </li>
    {/each}
  </ul>
{:else}
  <ul class="surface divide-y divide-line">
    {#each list.items as entry (key(entry))}
      <li>
        <button
          type="button"
          class="flex min-h-11 w-full items-center gap-2 px-3 py-2 text-left text-body hover:bg-surface-2 {selected ===
          key(entry)
            ? 'bg-accent-soft'
            : ''}"
          aria-current={selected === key(entry) ? 'true' : undefined}
          onclick={() => pick(entry)}
        >
          <Icon name={entry.is_dir ? 'folder' : 'film'} class="text-fg-3" />
          <span class="min-w-0 flex-1 break-all">
            {entry.title ? `${entry.title} (${entry.name})` : entry.name}
            {#if entry.id}<span class="block text-meta text-fg-3">{cardLine(entry)}</span>{/if}
          </span>
          {#if !entry.is_dir}
            <span class="text-meta text-fg-3">{formatBytes(entry.size_bytes)}</span>
          {/if}
        </button>
      </li>
    {/each}
  </ul>
{/if}
{#if error}
  <ErrorState message={error} onretry={() => load(list.more)} />
{:else if list.loading}
  <p class="text-body text-fg-2" role="status">Loading</p>
{:else if list.cursor}
  <button type="button" class="btn" onclick={() => load(list.more)}>Load more</button>
{:else if !list.items.length}
  <EmptyState icon="folder" {...empty} />
{/if}
