<!-- Picks an excerpt of one file for a blind round. -->
<script lang="ts">
  import Icon from '../ui/Icon.svelte';
  import { formatTime, parseTime } from '#lib/format.js';
  import { basket } from '#lib/stores/basket.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';

  let { root, path, duration }: { root: string; path: string; duration: number } = $props();

  let start = $state('0:00');
  let seconds = $state(20);
  const startS = $derived(parseTime(start));
  const inside = $derived(startS !== null && startS < duration);

  function add(e: SubmitEvent) {
    e.preventDefault();
    if (startS === null) return;
    const error = basket.add({ root, path, start_s: startS, seconds });
    if (error) toast.error(error);
    else toast.success(`Added ${formatTime(startS)} + ${seconds} s to the round`);
  }
</script>

<form class="space-y-2" onsubmit={add}>
  <h3 class="text-body font-semibold">Excerpt for a blind round</h3>
  <div class="grid grid-cols-2 gap-2">
    <label class="block text-meta text-fg-2">
      Start (m:ss)
      <input class="input mt-1 w-full" bind:value={start} aria-invalid={!inside} />
    </label>
    <label class="block text-meta text-fg-2">
      Length (2 to 60 s)
      <input
        class="input mt-1 w-full"
        type="number"
        min="2"
        max="60"
        required
        bind:value={seconds}
      />
    </label>
  </div>
  {#if !inside}
    <p class="text-meta text-danger-text">Give a start inside the video.</p>
  {/if}
  <button type="submit" class="btn" disabled={!inside}>
    <Icon name="plus" /> Add to blind round
  </button>
</form>
