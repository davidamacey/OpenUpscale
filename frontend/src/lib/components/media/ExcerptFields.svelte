<!-- Where an excerpt starts and how long it is, and what is wrong with that. -->
<script lang="ts">
  import type { Excerpt } from '#lib/excerpt.svelte.js';

  let { excerpt }: { excerpt: Excerpt } = $props();
</script>

<div class="grid grid-cols-2 gap-2">
  <label class="block text-meta text-fg-2">
    Start (m:ss)
    <input class="input mt-1 w-full" bind:value={excerpt.start} aria-invalid={!excerpt.inside} />
  </label>
  <label class="block text-meta text-fg-2">
    Length ({excerpt.min} to {excerpt.max} s)
    <input
      class="input mt-1 w-full"
      type="number"
      min={excerpt.min}
      max={excerpt.inside ? excerpt.most : excerpt.max}
      required
      bind:value={excerpt.seconds}
    />
  </label>
</div>
{#if !excerpt.inside}
  <p class="text-meta text-danger-text">
    Give a start at least {excerpt.min} s before the end of the video.
  </p>
{:else if excerpt.seconds > excerpt.most}
  <p class="text-meta text-danger-text">
    {excerpt.most < excerpt.max
      ? `Only ${excerpt.most} s are left after that start.`
      : `At most ${excerpt.max} s.`}
  </p>
{/if}
