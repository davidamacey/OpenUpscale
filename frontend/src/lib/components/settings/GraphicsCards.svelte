<!-- The graphics cards of the workers: how full they are, what they do, and whether the app may use them. -->
<script lang="ts">
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { formatMb } from '#lib/format.js';
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import { systemStore } from '#lib/stores/system.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { Gpu } from '#lib/api/types.js';

  let { gpus }: { gpus: Gpu[] } = $props();
  let busy = $state(false);
  const cards = $derived(gpus.map((gpu) => ({ gpu, state: stateOf(gpu) })));

  function stateOf(gpu: Gpu): { text: string; tone: string } {
    if (!gpu.online) return { text: 'Not running', tone: 'chip-danger' };
    if (!gpu.enabled) return { text: gpu.busy ? 'Finishing its work' : 'Off', tone: '' };
    if (gpu.busy) return { text: 'Working', tone: 'chip-warn' };
    return gpu.hold
      ? { text: 'Waiting', tone: 'chip-warn' }
      : { text: 'Free', tone: 'chip-success' };
  }

  const labels = (gpu: Gpu) =>
    optionsStore.all.codecs
      .filter((codec) => gpu.encodes.includes(codec.value))
      .map((codec) => codec.label)
      .join(', ');

  async function change(gpu: Gpu, box: HTMLInputElement) {
    busy = true;
    try {
      await api.switchGpu(gpu.index, box.checked);
      await systemStore.load();
    } catch (err) {
      toast.error(errorText(err));
      box.checked = gpu.enabled;
    } finally {
      busy = false;
    }
  }
</script>

<section class="surface space-y-3 p-4">
  <h2 class="text-title font-semibold">Graphics cards</h2>
  {#each cards as { gpu, state } (gpu.index)}
    <div class="space-y-1">
      <div class="flex flex-wrap items-center gap-2">
        <p class="mr-auto text-body">Card {gpu.index}: {gpu.name}</p>
        <span class="chip {state.tone}">{state.text}</span>
        <label class="flex items-center gap-2 text-body">
          <input
            type="checkbox"
            checked={gpu.enabled}
            disabled={busy}
            onchange={(e) => change(gpu, e.currentTarget)}
          />
          Use card {gpu.index}
        </label>
      </div>
      {#if gpu.memory_total_mb}
        <p class="text-meta text-fg-2">
          {formatMb(gpu.memory_used_mb)} of {formatMb(gpu.memory_total_mb)} in use
        </p>
        <progress
          class="progress"
          aria-label="Memory of card {gpu.index}"
          max={gpu.memory_total_mb}
          value={gpu.memory_used_mb}
        ></progress>
      {/if}
      {#if gpu.encodes.length}
        <p class="text-meta text-fg-2">Encodes {labels(gpu)}</p>
      {/if}
      {#if gpu.online && gpu.enabled && gpu.hold}
        <p class="text-body text-warn-text">{gpu.hold}</p>
      {/if}
    </div>
  {:else}
    <p class="text-body text-fg-2">No graphics card reported.</p>
  {/each}
  <p class="text-meta text-fg-3">
    A card that is switched off finishes its video and takes no new one. To add or remove a card,
    run
    <code>./setup-openupscale.sh --gpu 0,2</code>, then <code>./openupscale.sh start</code>.
  </p>
</section>
