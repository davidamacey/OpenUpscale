<!-- The uploads that are there: open one, or delete it. -->
<script lang="ts">
  import DeleteUpload from './DeleteUpload.svelte';
  import Icon from '../ui/Icon.svelte';
  import { formatBytes, formatDate } from '#lib/format.js';
  import type { UploadSet } from '#lib/api/types.js';

  let {
    sets,
    opened = null,
    onopen,
    onremove,
  }: {
    sets: UploadSet[];
    /** The folder of the one that is shown. */
    opened?: string | null;
    /** Without it they are only listed. */
    onopen?: (set: UploadSet) => void;
    onremove: (set: UploadSet, results: boolean) => Promise<void>;
  } = $props();

  let deleting = $state<UploadSet | null>(null);

  function contents(set: UploadSet): string {
    const files = set.ready + set.checking + set.receiving;
    const thing = set.media === 'photo' ? 'photo' : 'video';
    return `${files} ${files === 1 ? thing : `${thing}s`}, ${formatBytes(set.bytes)}`;
  }
</script>

{#if sets.length}
  <ul class="divide-y divide-line rounded-card border border-line" aria-label="Uploads">
    {#each sets as set (set.id)}
      <li class="flex items-center gap-2 px-3 py-2 {set.path === opened ? 'bg-accent-soft' : ''}">
        <div class="mr-auto min-w-0">
          <p class="truncate text-body font-semibold" title={set.name}>{set.name}</p>
          <p class="text-meta text-fg-3">
            {contents(set)}, kept until {formatDate(set.kept_until)}
          </p>
        </div>
        {#if onopen}
          <button
            type="button"
            class="btn-sm"
            aria-pressed={set.path === opened}
            aria-label="Open {set.name}"
            disabled={!set.ready}
            onclick={() => onopen(set)}
          >
            {set.path === opened ? 'Open' : 'Show'}
          </button>
        {/if}
        <button
          type="button"
          class="btn-sm btn-ghost btn-icon"
          aria-label="Delete {set.name}"
          onclick={() => (deleting = set)}
        >
          <Icon name="trash-2" size={16} />
        </button>
      </li>
    {/each}
  </ul>
{/if}

{#if deleting}
  <DeleteUpload set={deleting} {onremove} onclose={() => (deleting = null)} />
{/if}
