<!-- One folder of a media root, a page at a time. -->
<script lang="ts">
  import { onMount } from 'svelte';
  import EmptyState from '../ui/EmptyState.svelte';
  import ErrorState from '../ui/ErrorState.svelte';
  import Icon from '../ui/Icon.svelte';
  import MediaCard from './MediaCard.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { formatBytes } from '#lib/format.js';
  import type { MediaEntry } from '#lib/api/types.js';
  import type { MediaView } from '#lib/gallery.js';

  let {
    root,
    path,
    view,
    selected,
    onopen,
    onselect,
  }: {
    root: string;
    path: string;
    view: MediaView;
    selected: string | null;
    onopen: (path: string) => void;
    onselect: (entry: MediaEntry) => void;
  } = $props();

  let entries = $state<MediaEntry[]>([]);
  let cursor = $state<string | null>(null);
  let loading = $state(true);
  let error = $state('');

  const pick = (entry: MediaEntry) => (entry.is_dir ? onopen(entry.path) : onselect(entry));

  async function load() {
    loading = true;
    error = '';
    try {
      const page = await api.browse(root, path, cursor);
      entries = [...entries, ...page.items];
      cursor = page.next_cursor;
    } catch (err) {
      error = errorText(err);
    } finally {
      loading = false;
    }
  }

  onMount(() => void load());
</script>

{#if view === 'grid'}
  <ul class="grid grid-cols-[repeat(auto-fill,minmax(10rem,1fr))] items-start gap-3">
    {#each entries as entry (entry.path)}
      <li class="min-w-0">
        <MediaCard {entry} selected={selected === entry.path} onpick={() => pick(entry)} />
      </li>
    {/each}
  </ul>
{:else}
  <ul class="surface divide-y divide-line">
    {#each entries as entry (entry.path)}
      <li>
        <button
          type="button"
          class="flex min-h-11 w-full items-center gap-2 px-3 py-2 text-left text-body hover:bg-surface-2 {selected ===
          entry.path
            ? 'bg-accent-soft'
            : ''}"
          aria-current={selected === entry.path ? 'true' : undefined}
          onclick={() => pick(entry)}
        >
          <Icon name={entry.is_dir ? 'folder' : 'film'} class="text-fg-3" />
          <span class="min-w-0 flex-1 break-all">
            {entry.title ? `${entry.title} (${entry.name})` : entry.name}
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
  <ErrorState message={error} onretry={load} />
{:else if loading}
  <p class="text-body text-fg-2" role="status">Loading</p>
{:else if cursor}
  <button type="button" class="btn" onclick={load}>Load more</button>
{:else if !entries.length}
  <EmptyState icon="folder" title="Nothing here" description="This folder holds no videos." />
{/if}
