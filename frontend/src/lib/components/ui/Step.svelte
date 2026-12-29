<!-- One of the steps from a file to its upscale. -->
<script lang="ts">
  import type { Snippet } from 'svelte';

  let {
    number,
    title,
    pinned = false,
    actions,
    children,
  }: {
    number: number;
    title: string;
    /** Stays in sight at the end of a panel that scrolls. */
    pinned?: boolean;
    actions?: Snippet;
    children: Snippet;
  } = $props();

  const id = $props.id();
</script>

<section
  aria-labelledby={id}
  class="space-y-3 {pinned
    ? 'sticky bottom-0 z-20 lg:-bottom-4 -mx-4 -mb-4 border-t border-line-strong bg-surface-1 p-4'
    : ''}"
>
  <div class="flex flex-wrap items-center gap-2">
    <span
      aria-hidden="true"
      class="flex size-6 shrink-0 items-center justify-center rounded-full bg-accent-soft text-meta font-semibold text-accent-text"
    >
      {number}
    </span>
    <h2 {id} class="mr-auto text-title font-semibold">{title}</h2>
    {@render actions?.()}
  </div>
  {@render children()}
</section>
