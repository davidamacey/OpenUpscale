<!-- What the app is, opened from the logo. The rest is what Settings shows. -->
<script lang="ts">
  import Modal from '../Modal.svelte';
  import About from '../settings/About.svelte';
  import ErrorState from '../ui/ErrorState.svelte';
  import Skeleton from '../ui/Skeleton.svelte';
  import { systemStore } from '#lib/stores/system.svelte.js';

  let { onclose }: { onclose: () => void } = $props();
</script>

<Modal title="About OpenUpscale" {onclose}>
  <div class="space-y-4">
    <div class="flex items-center gap-3">
      <img src="/favicon.svg" alt="" class="size-12 shrink-0" />
      <p class="text-body text-fg-2">
        Make old video and photos sharper and bigger, on your own NVIDIA GPU. Nothing leaves your
        machine.
      </p>
    </div>
    {#if systemStore.data}
      <About system={systemStore.data} bare />
    {:else if systemStore.error}
      <ErrorState message={systemStore.error} onretry={systemStore.load} />
    {:else}
      <Skeleton />
    {/if}
  </div>
</Modal>
