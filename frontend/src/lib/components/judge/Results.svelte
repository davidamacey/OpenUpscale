<!-- How each model did over the scored rounds, and the model chosen for each kind of source. -->
<script lang="ts">
  import EmptyState from '../ui/EmptyState.svelte';
  import { SOURCE_KINDS, sourceKinds } from '#lib/api/options.js';
  import type { Engine, Profile, Result, SourceKind } from '#lib/api/types.js';

  let {
    results,
    profiles,
    engines,
    onchoose,
  }: {
    results: Result[];
    profiles: Profile[];
    engines: Engine[];
    onchoose: (kind: SourceKind, engine: string) => void;
  } = $props();

  const engineName = (id: string) => engines.find((e) => e.id === id)?.name ?? id;
  const profileOf = (kind: SourceKind) =>
    profiles.find((p) => p.source_kind === kind)?.engine ?? '';
</script>

<section class="space-y-3">
  <h2 class="text-title font-semibold">Model used for each kind of source</h2>
  <div class="card-grid">
    {#each sourceKinds as kind (kind)}
      <label class="surface block p-3 text-meta text-fg-2">
        {SOURCE_KINDS[kind]}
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
          </tr>
        </thead>
        <tbody>
          {#each results as r (`${r.source_kind}/${r.engine}`)}
            <tr class="border-b border-line last:border-0">
              <td class="p-2">{SOURCE_KINDS[r.source_kind]}</td>
              <td class="p-2">{engineName(r.engine)}</td>
              <td class="p-2">{r.wins} of {r.clips}</td>
              <td class="p-2">{r.held_out_wins} of {r.held_out_clips}</td>
              <td class="p-2">{r.severe}</td>
              <td class="p-2">
                <span class="chip {r.passes ? 'chip-success' : ''}">
                  {r.passes ? 'Passes' : 'Not passed'}
                </span>
              </td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
  {:else}
    <EmptyState title="No results yet" description="Score a round and its results appear here." />
  {/if}
</section>
