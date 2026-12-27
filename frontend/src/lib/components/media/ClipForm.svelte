<!-- Picks an excerpt of one file for a blind round. -->
<script lang="ts">
  import Icon from '../ui/Icon.svelte';
  import { formatTime, parseTime } from '#lib/format.js';
  import { MAX_SECONDS, MIN_SECONDS } from '#lib/basket.js';
  import { basket } from '#lib/stores/basket.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';

  let { root, path, duration }: { root: string; path: string; duration: number } = $props();

  let start = $state('0:00');
  let seconds = $state(20);
  const startS = $derived(parseTime(start));
  /** The longest excerpt that fits after the start; 0 when the start is not a time. */
  const most = $derived(startS === null ? 0 : Math.min(MAX_SECONDS, Math.floor(duration - startS)));
  const inside = $derived(most >= MIN_SECONDS);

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
      Length ({MIN_SECONDS} to {MAX_SECONDS} s)
      <input
        class="input mt-1 w-full"
        type="number"
        min={MIN_SECONDS}
        max={inside ? most : MAX_SECONDS}
        required
        bind:value={seconds}
      />
    </label>
  </div>
  {#if !inside}
    <p class="text-meta text-danger-text">
      Give a start at least {MIN_SECONDS} s before the end of the video.
    </p>
  {:else if seconds > most}
    <p class="text-meta text-danger-text">
      {most < MAX_SECONDS
        ? `Only ${most} s are left after that start.`
        : `At most ${MAX_SECONDS} s.`}
    </p>
  {/if}
  <button type="submit" class="btn" disabled={!inside || seconds > most}>
    <Icon name="plus" /> Add to blind round
  </button>
</form>
