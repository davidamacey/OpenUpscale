<script lang="ts">
  import { onMount } from 'svelte';
  import TaskPanel from '#lib/components/TaskPanel.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import Skeleton from '#lib/components/ui/Skeleton.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import type { Engine } from '#lib/api/types.js';

  let engines = $state<Engine[] | null>(null);
  let error = $state('');

  async function load() {
    error = '';
    try {
      engines = await api.engines();
    } catch (err) {
      error = errorText(err);
    }
  }

  onMount(() => void load());
</script>

<PageShell title="Models">
  <PageHeader
    title="Models"
    description="What can upscale. Pick them for a round on Judge, or for the queue on Videos."
  />
  <div class="space-y-4">
    <TaskPanel
      title="Model download"
      description="Fetches every missing model into the model store and checks it."
      action="Download models"
      icon="download"
      load={api.download}
      start={api.startDownload}
      ondone={load}
    />
    {#if error}
      <ErrorState message={error} onretry={load} />
    {:else if !engines}
      <Skeleton />
    {:else}
      <div class="card-grid">
        {#each engines as engine (engine.id)}
          <article class="surface space-y-2 p-4">
            <div class="flex items-start justify-between gap-2">
              <h2 class="text-title font-semibold">{engine.name}</h2>
              <span class="chip {engine.installed ? 'chip-success' : 'chip-warn'}">
                {engine.installed ? 'Installed' : 'Not installed'}
              </span>
            </div>
            <p class="text-body text-fg-2">{engine.description}</p>
            <p class="text-meta text-fg-3">Licence: {engine.licence}</p>
          </article>
        {/each}
      </div>
    {/if}
  </div>
</PageShell>
