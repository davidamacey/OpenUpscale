<!-- One folder of a media root, a page at a time. -->
<script lang="ts">
  import { onMount } from 'svelte';
  import EmptyState from '../ui/EmptyState.svelte';
  import ErrorState from '../ui/ErrorState.svelte';
  import Icon from '../ui/Icon.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { formatBytes } from '#lib/format.js';
  import type { MediaEntry } from '#lib/api/types.js';

  let {
    root,
    path,
    selected,
    onopen,
    onselect,
  }: {
    root: string;
    path: string;
    selected: string | null;
    onopen: (path: string) => void;
    onselect: (path: string) => void;
  } = $props();

  let entries = $state<MediaEntry[]>([]);
  let cursor = $state<string | null>(null);
  let loading = $state(true);
  let error = $state('');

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
        onclick={() => (entry.is_dir ? onopen(entry.path) : onselect(entry.path))}
      >
        <Icon name={entry.is_dir ? 'folder' : 'film'} class="text-fg-3" />
        <span class="min-w-0 flex-1 break-all">{entry.name}</span>
        {#if !entry.is_dir}
          <span class="text-meta text-fg-3">{formatBytes(entry.size_bytes)}</span>
        {/if}
      </button>
    </li>
  {/each}
</ul>
{#if error}
  <ErrorState message={error} onretry={load} />
{:else if loading}
  <p class="text-body text-fg-2" role="status">Loading</p>
{:else if cursor}
  <button type="button" class="btn" onclick={load}>Load more</button>
{:else if !entries.length}
  <EmptyState icon="folder" title="Nothing here" description="This folder holds no videos." />
{/if}
