<!-- Picks an excerpt of one file for a blind round. -->
<script lang="ts">
  import { untrack } from 'svelte';
  import Icon from '../ui/Icon.svelte';
  import ExcerptFields from './ExcerptFields.svelte';
  import { Excerpt } from '#lib/excerpt.svelte.js';
  import { formatTime } from '#lib/format.js';
  import { MAX_SECONDS, MIN_SECONDS } from '#lib/basket.js';
  import { basket } from '#lib/stores/basket.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';

  let { root, path, duration }: { root: string; path: string; duration: number } = $props();

  const excerpt = untrack(
    () => new Excerpt({ duration, min: MIN_SECONDS, max: MAX_SECONDS }, '0:00', 20)
  );

  function add(e: SubmitEvent) {
    e.preventDefault();
    const { startS, seconds } = excerpt;
    if (startS === null) return;
    const error = basket.add({ root, path, start_s: startS, seconds });
    if (error) toast.error(error);
    else toast.success(`Added ${formatTime(startS)} + ${seconds} s to the round`);
  }
</script>

<form class="space-y-2" onsubmit={add}>
  <h3 class="text-body font-semibold">Excerpt for a blind round</h3>
  <ExcerptFields {excerpt} />
  <button type="submit" class="btn" disabled={!excerpt.valid}>
    <Icon name="plus" /> Add to blind round
  </button>
</form>
