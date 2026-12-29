<script lang="ts">
  import { onMount } from 'svelte';
  import ModelCard from '#lib/components/models/ModelCard.svelte';
  import EmptyState from '#lib/components/ui/EmptyState.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import FilterSelect from '#lib/components/ui/FilterSelect.svelte';
  import Icon from '#lib/components/ui/Icon.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import Skeleton from '#lib/components/ui/Skeleton.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { labels } from '#lib/choices.js';
  import { isMoving } from '#lib/models.js';
  import { poll } from '#lib/poll.js';
  import { optionsStore, photoOptionsStore } from '#lib/stores/options.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import { UrlFilters } from '#lib/urlFilters.svelte.js';
  import type { Engine, Preset } from '#lib/api/types.js';

  const MEDIA = { video: 'Videos', photo: 'Photos' };
  const kinds = labels(optionsStore.all.source_kinds);
  const filters = new UrlFilters('/models', {
    media: Object.keys(MEDIA),
    kind: Object.keys(kinds),
  });

  let engines = $state<Engine[] | null>(null);
  let presets = $state<Preset[]>([]);
  let error = $state('');
  let busy = $state(false);
  let stop = () => {};

  /** Of videos: a model for photos has none. */
  const kind = $derived(filters.values.media === 'photo' ? undefined : filters.values.kind);
  const shown = $derived(
    (engines ?? []).filter(
      ({ media, kinds }) =>
        (!filters.values.media || media.some((one) => one === filters.values.media)) &&
        (!kind || kinds.some((one) => one === kind))
    )
  );
  const groups = $derived([
    { name: 'Ready', engines: shown.filter((engine) => engine.installed) },
    { name: 'Available', engines: shown.filter((engine) => !engine.installed) },
  ]);

  /** Asks again for as long as a file is being fetched, checked or removed. */
  function follow() {
    stop();
    stop = poll(async () => {
      try {
        [engines, presets] = await Promise.all([api.engines(), api.presets()]);
        error = '';
      } catch (err) {
        error = errorText(err);
        return engines?.some(isMoving) ?? false;
      }
      return engines.some(isMoving);
    }, 2000);
  }

  async function act(action: () => Promise<Engine | Engine[]>) {
    busy = true;
    try {
      const changed = [await action()].flat();
      engines = (engines ?? []).map((e) => changed.find((c) => c.id === e.id) ?? e);
      follow();
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }

  onMount(() => {
    void photoOptionsStore.load();
    follow();
    return () => stop();
  });
</script>

<PageShell title="Models">
  <PageHeader
    title="Models"
    description="What can upscale. Pick them on Videos and Photos, or for a round on Judge."
  >
    {#snippet actions()}
      <button
        type="button"
        class="btn"
        disabled={busy || !engines}
        onclick={() => act(api.downloadSuggested)}
      >
        <Icon name="download" /> Download the suggested ones
      </button>
    {/snippet}
  </PageHeader>
  <div class="space-y-6">
    <div class="flex flex-wrap items-center gap-3">
      <FilterSelect
        label="Videos or photos"
        all="Videos and photos"
        options={MEDIA}
        value={filters.values.media}
        onchange={(value) => filters.set('media', value)}
      />
      {#if filters.values.media !== 'photo'}
        <FilterSelect
          label="Kind of source"
          all="Every kind of source"
          options={kinds}
          value={filters.values.kind}
          onchange={(value) => filters.set('kind', value)}
        />
      {/if}
      <p class="text-meta text-fg-3">
        The suggested ones are those the presets start with, and what the AI grade needs.
      </p>
    </div>
    {#if error}<ErrorState message={error} onretry={follow} />{/if}
    {#if engines}
      {#each groups as group (group.name)}
        {#if group.engines.length}
          <section class="space-y-3" aria-labelledby="models-{group.name}">
            <h2 id="models-{group.name}" class="text-title font-semibold">{group.name}</h2>
            <div class="card-grid">
              {#each group.engines as engine (engine.id)}
                <ModelCard
                  {engine}
                  {presets}
                  {busy}
                  ondownload={() => act(() => api.downloadEngine(engine.id))}
                  onverify={() => act(() => api.verifyEngine(engine.id))}
                  onremove={() => act(() => api.removeEngine(engine.id))}
                />
              {/each}
            </div>
          </section>
        {/if}
      {/each}
      {#if !shown.length}
        <EmptyState title="No model for that" description="Choose another filter." />
      {/if}
    {:else if !error}
      <Skeleton />
    {/if}
  </div>
</PageShell>
