<!-- On a phone: what is chosen, and the way to the next step. It stays at the bottom of the screen. -->
<script lang="ts">
  import type { Snippet } from 'svelte';

  let {
    label,
    text,
    onnext,
    children,
  }: { label: string; text: string; onnext: () => void; children?: Snippet } = $props();
</script>

<section
  aria-label={label}
  class="fixed inset-x-0 bottom-0 z-30 flex items-center gap-2 border-t border-line-strong bg-surface-1 px-4 py-3 shadow-e3 lg:hidden"
>
  <p class="mr-auto min-w-0 truncate text-body">{text}</p>
  {@render children?.()}
  <button type="button" class="btn btn-primary" onclick={onnext}>Continue</button>
</section>
