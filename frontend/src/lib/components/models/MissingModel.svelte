<!-- Says that a model cannot be used yet, and downloads it in place. Shows nothing for one that can be used. -->
<script lang="ts">
  import { untrack } from 'svelte';
  import Icon from '../ui/Icon.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { formatBytes } from '#lib/format.js';
  import { isMoving, stateText } from '#lib/models.js';
  import { poll } from '#lib/poll.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { Engine } from '#lib/api/types.js';

  let { engine, engines = $bindable() }: { engine: Engine; engines: Engine[] } = $props();

  let busy = $state(false);
  const moving = $derived(isMoving(engine));

  $effect(() => {
    if (!moving) return;
    return untrack(() =>
      poll(async () => {
        engines = await api.engines();
        return true;
      }, 2000)
    );
  });

  async function download() {
    busy = true;
    try {
      const changed = await api.downloadEngine(engine.id);
      engines = engines.map((one) => (one.id === changed.id ? changed : one));
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }
</script>

{#if engine.state === 'unavailable'}
  <p class="text-body text-warn-text" role="status">
    {engine.name} cannot run here: {engine.note}. Choose another model below.
  </p>
{:else if !engine.installed}
  <div class="space-y-2 rounded-control border border-warn-line bg-warn-soft p-3" role="status">
    {#if moving}
      <p class="text-body">{engine.name}</p>
      <p class="text-meta text-fg-2">{stateText(engine)}</p>
      {#if engine.state === 'downloading'}
        <progress
          class="progress"
          aria-label="Download of {engine.name}"
          max={engine.size_bytes}
          value={engine.bytes_done}
        ></progress>
      {/if}
    {:else}
      <p class="text-body">{engine.name} is not downloaded.</p>
      {#if engine.note}<p class="text-meta text-warn-text">{engine.note}</p>{/if}
      <button type="button" class="btn" disabled={busy} onclick={download}>
        <Icon name="download" /> Download ({formatBytes(engine.size_bytes)})
      </button>
    {/if}
  </div>
{/if}
