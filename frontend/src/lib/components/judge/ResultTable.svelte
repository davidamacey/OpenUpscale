<!-- How the models did, for videos or for photos. -->
<script lang="ts">
  import { kindLabel } from '#lib/kinds.js';
  import type { Result } from '#lib/api/types.js';

  let {
    title,
    rows,
    engineName,
    graded,
    unit,
  }: {
    title: string;
    rows: Result[];
    engineName: (id: string) => string;
    /** Whether the AI grades this kind of file at all. */
    graded: boolean;
    /** What was judged, in the plural. */
    unit: string;
  } = $props();
</script>

<h3 class="text-body font-semibold">{title}</h3>
<div class="surface overflow-x-auto">
  <table aria-label={title} class="w-full text-left text-body">
    <thead class="text-meta text-fg-3">
      <tr class="border-b border-line">
        <th class="p-2">Kind of source</th>
        <th class="p-2">Model</th>
        <th class="p-2">{unit} won</th>
        <th class="p-2">Held-out won</th>
        <th class="p-2">Severe</th>
        <th class="p-2">Rule</th>
        {#if graded}
          <th class="p-2">AI grade (median)</th>
          <th class="p-2">AI flagged</th>
        {/if}
      </tr>
    </thead>
    <tbody>
      {#each rows as r (`${r.source_kind}/${r.engine}`)}
        <tr class="border-b border-line last:border-0">
          <td class="p-2">{kindLabel(r.source_kind)}</td>
          <td class="p-2">{engineName(r.engine)}</td>
          <td class="p-2">{r.wins} of {r.clips}</td>
          <td class="p-2">{r.held_out_wins} of {r.held_out_clips}</td>
          <td class="p-2">{r.severe}</td>
          <td class="p-2">
            <span class="chip {r.passes ? 'chip-success' : ''}">
              {r.passes ? 'Passes' : 'Not passed'}
            </span>
          </td>
          {#if graded}
            <td class="p-2">{r.median_grade ?? 'None'}</td>
            <td class="p-2">{r.flagged_clips} of {r.graded_clips}</td>
          {/if}
        </tr>
      {/each}
    </tbody>
  </table>
</div>
