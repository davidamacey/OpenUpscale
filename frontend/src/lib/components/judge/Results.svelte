<!-- How each model did over the scored rounds, and the model chosen for each kind of source. -->
<script lang="ts">
  import EmptyState from '../ui/EmptyState.svelte';
  import { labelOf } from '#lib/choices.js';
  import { followers } from '#lib/lastPreset.js';
  import { trustLine } from '#lib/grade.js';
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import type { Agreement, Engine, Preset, Profile, Result, SourceKind } from '#lib/api/types.js';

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
    onchoose: (kind: SourceKind, engine: string) => void;
  } = $props();

  const kinds = optionsStore.all.source_kinds;
  const engineName = (id: string) => engines.find((e) => e.id === id)?.name ?? id;
  const profileOf = (kind: SourceKind) =>
    profiles.find((p) => p.source_kind === kind)?.engine ?? '';
</script>

<section class="space-y-3">
  <h2 class="text-title font-semibold">Model used for each kind of source</h2>
  <p class="text-body text-fg-2">
    Your presets for that kind of source use it from the next video you queue.
  </p>
  <div class="card-grid">
    {#each kinds as { value: kind, label } (kind)}
      <label class="surface block p-3 text-meta text-fg-2">
        {label}
        <select
          class="select mt-1 w-full"
          value={profileOf(kind)}
          onchange={(e) => onchoose(kind, e.currentTarget.value)}
        >
          <option value="" disabled>Not chosen</option>
          {#each engines as engine (engine.id)}
            <option value={engine.id}>{engine.name}</option>
          {/each}
        </select>
        <span class="mt-1 block">Used by: {followers(presets, kind)}</span>
      </label>
    {/each}
  </div>

  <h2 class="pt-3 text-title font-semibold">Results</h2>
  <p class="text-body text-fg-2">
    A model passes when it wins at least six of eight held-out clips with no severe defect.
  </p>
  {#if results.length}
    <div class="surface overflow-x-auto">
      <table class="w-full text-left text-body">
        <thead class="text-meta text-fg-3">
          <tr class="border-b border-line">
            <th class="p-2">Kind of source</th>
            <th class="p-2">Model</th>
            <th class="p-2">Clips won</th>
            <th class="p-2">Held-out won</th>
            <th class="p-2">Severe</th>
            <th class="p-2">Rule</th>
            <th class="p-2">AI grade (median)</th>
            <th class="p-2">AI flagged</th>
          </tr>
        </thead>
        <tbody>
          {#each results as r (`${r.source_kind}/${r.engine}`)}
            <tr class="border-b border-line last:border-0">
              <td class="p-2">{labelOf(kinds, r.source_kind)}</td>
              <td class="p-2">{engineName(r.engine)}</td>
              <td class="p-2">{r.wins} of {r.clips}</td>
              <td class="p-2">{r.held_out_wins} of {r.held_out_clips}</td>
              <td class="p-2">{r.severe}</td>
              <td class="p-2">
                <span class="chip {r.passes ? 'chip-success' : ''}">
                  {r.passes ? 'Passes' : 'Not passed'}
                </span>
              </td>
              <td class="p-2">{r.median_grade ?? 'None'}</td>
              <td class="p-2">{r.flagged_clips} of {r.graded_clips}</td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
    <div class="space-y-1 text-body text-fg-2">
      <p>
        The AI grade compares each version with a plain resize, which is 50. It never decides a
        winner.
      </p>
      {#each agreement as a (a.source_kind)}
        <p>{trustLine(a, a.source_kind ? labelOf(kinds, a.source_kind) : '')}</p>
      {/each}
    </div>
  {:else}
    <EmptyState title="No results yet" description="Score a round and its results appear here." />
  {/if}
</section>
