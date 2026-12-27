<script lang="ts">
  import '../app.css';
  import { onMount, untrack, type Snippet } from 'svelte';
  import Announcer from '#lib/components/Announcer.svelte';
  import SignIn from '#lib/components/shell/SignIn.svelte';
  import AppSidebar from '#lib/components/shell/AppSidebar.svelte';
  import StatusBar from '#lib/components/shell/StatusBar.svelte';
  import ShortcutsDialog from '#lib/components/ShortcutsDialog.svelte';
  import Toasts from '#lib/components/Toasts.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import { sessionStore } from '#lib/stores/session.svelte.js';
  import { systemStore } from '#lib/stores/system.svelte.js';

  let { children }: { children: Snippet } = $props();

  onMount(() => {
    void sessionStore.load().catch(() => undefined);
  });
  const ready = $derived(sessionStore.settled && !sessionStore.locked);
  $effect(() => (ready ? systemStore.watch() : undefined));
  $effect(() => {
    if (ready && !untrack(() => optionsStore.data)) void optionsStore.load();
  });

  // Kept once shown, only hidden: signing in again must not lose unsaved scores.
  let opened = $state(false);
  $effect(() => {
    if (ready && optionsStore.data) opened = true;
  });
</script>

{#if sessionStore.locked}
  <SignIn />
{/if}
{#if ready && !opened && optionsStore.error}
  <div class="p-4">
    <ErrorState message={optionsStore.error} onretry={optionsStore.load} />
  </div>
{/if}
{#if opened}
  <div hidden={sessionStore.locked}>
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
  </div>
{/if}

<Toasts />
<ShortcutsDialog />
<Announcer />
