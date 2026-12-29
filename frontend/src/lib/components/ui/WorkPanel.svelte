<!-- The steps after the first: beside the list on a wide screen, in a drawer over it on a phone. -->
<script lang="ts">
  import type { Snippet } from 'svelte';
  import { MediaQuery } from 'svelte/reactivity';
  import Modal from '../Modal.svelte';

  let {
    title,
    open = $bindable(),
    children,
  }: { title: string; /** The drawer. */ open: boolean; children: Snippet } = $props();

  /** Tailwind's `lg`. */
  const wide = new MediaQuery('min-width: 64rem', true);
</script>

{#if wide.current}
  <aside
    aria-label={title}
    class="surface space-y-5 p-4 lg:sticky lg:top-4 lg:max-h-[calc(100dvh-14rem)] lg:overflow-y-auto"
  >
    {@render children()}
  </aside>
{:else if open}
  <Modal {title} side onclose={() => (open = false)}>
    <div class="space-y-5">{@render children()}</div>
  </Modal>
{/if}
