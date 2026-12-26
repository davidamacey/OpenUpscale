<script lang="ts">
  import '../app.css';
  import { onMount, type Snippet } from 'svelte';
  import Announcer from '#lib/components/Announcer.svelte';
  import AppSidebar from '#lib/components/shell/AppSidebar.svelte';
  import StatusBar from '#lib/components/shell/StatusBar.svelte';
  import ShortcutsDialog from '#lib/components/ShortcutsDialog.svelte';
  import Toasts from '#lib/components/Toasts.svelte';
  import { systemStore } from '#lib/stores/system.svelte.js';

  let { children }: { children: Snippet } = $props();

  onMount(() => systemStore.watch());
</script>

<a
  href="#main"
  class="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-control focus:bg-surface-3 focus:px-3 focus:py-2"
>
  Skip to content
</a>
<div class="min-h-dvh md:flex">
  <AppSidebar />
  <div class="min-w-0 flex-1">
    <StatusBar />
    <main id="main" tabindex="-1">
      {@render children()}
    </main>
  </div>
</div>

<Toasts />
<ShortcutsDialog />
<Announcer />
