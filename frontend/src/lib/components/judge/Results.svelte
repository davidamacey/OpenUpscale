<!-- How each model did over the scored rounds, and the model chosen for each kind of source. -->
<script lang="ts">
  import ResultTable from './ResultTable.svelte';
  import EmptyState from '../ui/EmptyState.svelte';
  import { followers } from '#lib/lastPreset.js';
  import { trustLine } from '#lib/grade.js';
  import { enlarging, kindLabel, kindsOf } from '#lib/kinds.js';
  import type { Agreement, AnyKind, Engine, Preset, Profile, Result } from '#lib/api/types.js';

  let {
    results,
    agreement,
    profiles,
    presets,
    engines,
    onchoose,
  }: {
    results: Result[];
    agreement: Agreement[];
    profiles: Profile[];
    presets: Preset[];
    engines: Engine[];
    onchoose: (kind: AnyKind, engine: string) => void;
  } = $props();

  const MEDIA = [
    { media: 'video', name: 'Videos', title: 'Results for videos', unit: 'Clips' },
    { media: 'photo', name: 'Photos', title: 'Results for photos', unit: 'Parts' },
  ] as const;
  const tables = $derived(
    MEDIA.map(({ media, title, unit }) => ({
      media,
      title,
      unit,
      rows: results.filter((r) => kindsOf(media).some(({ value }) => value === r.source_kind)),
    }))
  );
  const engineName = (id: string) => engines.find((e) => e.id === id)?.name ?? id;
  const profileOf = (kind: AnyKind) => profiles.find((p) => p.source_kind === kind)?.engine ?? '';
</script>

<section class="space-y-3">
  <h2 class="text-title font-semibold">Model used for each kind of source</h2>
  <p class="text-body text-fg-2">
    It is used from the next video or photo of that kind that you queue.
  </p>
  {#each MEDIA as { media, name } (media)}
    {#if kindsOf(media).length}
      <h3 class="text-body font-semibold">{name}</h3>
      <div class="card-grid">
        {#each kindsOf(media) as { value: kind, label } (kind)}
          <label class="surface block p-3 text-meta text-fg-2">
            {label}
            <select
              class="select mt-1 w-full"
              value={profileOf(kind)}
              onchange={(e) => onchoose(kind, e.currentTarget.value)}
            >
              <option value="" disabled>Not chosen</option>
              {#each enlarging(engines, media) as engine (engine.id)}
                <option value={engine.id}>{engine.name}</option>
              {/each}
            </select>
            {#if media === 'video'}
              <span class="mt-1 block">Used by: {followers(presets, kind)}</span>
            {/if}
          </label>
        {/each}
      </div>
    {/if}
  {/each}

  <h2 class="pt-3 text-title font-semibold">Results</h2>
  <p class="text-body text-fg-2">
    A model passes when it wins at least six of eight held-out clips with no severe defect.
  </p>
  {#if results.length}
    {#each tables as { media, title, unit, rows } (media)}
      {#if rows.length}
        <ResultTable {title} {rows} {unit} {engineName} graded={media === 'video'} />
      {/if}
    {/each}
    <div class="space-y-1 text-body text-fg-2">
      <p>
        The AI grade is for videos only. It compares each version with a plain resize, which is 50.
        It never decides a winner.
      </p>
      {#each agreement as a (a.source_kind)}
        <p>{trustLine(a, a.source_kind ? kindLabel(a.source_kind) : '')}</p>
      {/each}
    </div>
  {:else}
    <EmptyState title="No results yet" description="Score a round and its results appear here." />
  {/if}
</section>
