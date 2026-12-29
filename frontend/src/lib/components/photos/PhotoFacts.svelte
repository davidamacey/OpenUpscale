<!-- The photo that is looked at: its size, what it becomes, and what will be dropped or converted. -->
<script lang="ts">
  import { formatBytes } from '#lib/format.js';
  import type { PhotoInfo, PhotoScale } from '#lib/api/types.js';

  let {
    name,
    info,
    error,
    scale,
  }: { name: string; info: PhotoInfo | null; error: string; scale: PhotoScale } = $props();
</script>

<div class="space-y-1 rounded-control bg-surface-2 p-3">
  <p class="text-body font-semibold break-all">{name}</p>
  {#if error}
    <p class="text-body break-words text-warn-text" role="status">It cannot be taken: {error}</p>
  {:else if info}
    <p class="text-body">
      {info.width} x {info.height} becomes {info.width * scale} x {info.height * scale}
    </p>
    <p class="text-meta text-fg-3">
      {info.format}, {formatBytes(info.size_bytes)}, {info.bits} bits, {info.colour}{info.alpha
        ? ', with transparency'
        : ''}
    </p>
    {#each info.notes as note (note)}
      <p class="text-meta text-warn-text">{note}</p>
    {/each}
  {:else}
    <p class="text-meta text-fg-2" role="status">Reading the file</p>
  {/if}
</div>
