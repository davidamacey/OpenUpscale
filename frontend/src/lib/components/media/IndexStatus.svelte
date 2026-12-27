<!-- How complete the search is: the worker reads the media folders every hour, or when asked. -->
<script lang="ts">
  import { onMount } from 'svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { poll } from '#lib/poll.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { Task } from '#lib/api/types.js';

  let { onfinished }: { onfinished: () => void } = $props();

  let index = $state<Task | null>(null);
  let stop = () => {};
  const busy = $derived(index?.status === 'queued' || index?.status === 'running');

  function watch() {
    stop();
    stop = poll(async () => {
      const before = busy;
      index = await api.mediaIndex();
      if (before && !busy) onfinished();
      return busy;
    }, 3000);
  }

  async function start() {
    try {
      index = await api.startMediaIndex();
      watch();
    } catch (err) {
      toast.error(errorText(err));
    }
  }

  onMount(() => {
    watch();
    return () => stop();
  });
</script>

{#if index}
  <div class="flex flex-wrap items-center gap-2 text-meta text-fg-3">
    <p role="status">
      {#if busy}
        The media folders are being read{index.log ? `, ${index.log} so far` : ''}. New videos
        appear here as they are found.
      {:else if index.status === 'failed'}
        The media folders could not be read completely: some videos may be missing.
      {:else if index.log}
        {index.log} can be searched.
      {/if}
    </p>
    {#if !busy}
      <button type="button" class="btn-sm" onclick={start}>Look for new videos</button>
    {/if}
  </div>
{/if}
