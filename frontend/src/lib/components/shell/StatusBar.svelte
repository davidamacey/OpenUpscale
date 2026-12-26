<script lang="ts">
  import { resolve } from '$app/paths';
  import { formatMb } from '#lib/format.js';
  import { systemStore } from '#lib/stores/system.svelte.js';
</script>

<header
  class="flex min-h-11 flex-wrap items-center justify-end gap-2 border-b border-line px-4 py-2 md:px-6"
>
  {#if systemStore.error}
    <a href={resolve('/settings')} class="chip chip-danger">API not reachable</a>
  {:else if systemStore.data}
    <a
      href={resolve('/settings')}
      class="chip {systemStore.data.worker_online ? 'chip-success' : 'chip-danger'}"
    >
      Worker {systemStore.data.worker_online ? 'online' : 'offline'}
    </a>
    {#each systemStore.data.gpus as gpu (gpu.index)}
      <span class="chip" title={gpu.name}>
        GPU {gpu.index}: {formatMb(gpu.memory_used_mb)} / {formatMb(gpu.memory_total_mb)}
      </span>
    {/each}
  {/if}
</header>
