<!--
  One clip's marks. Once the round is scored the server sends the engines and the AI grades, and they are
  shown.
-->
<script lang="ts">
  import { gradeLabel, partLines } from '#lib/grade.js';
  import type { Draft } from '#lib/scoring.js';
  import type { Clip, Engine } from '#lib/api/types.js';

  let {
    clip,
    photo,
    draft = $bindable(),
    scored,
    engines,
    ondraft,
  }: {
    clip: Clip;
    /** Then it is also asked whether it is still the same picture. */
    photo: boolean;
    draft: Draft;
    scored: boolean;
    engines: Engine[];
    ondraft: () => void;
  } = $props();

  const SAME = 'Is it still the same picture?';
  const engineName = (id: string) => engines.find((e) => e.id === id)?.name ?? id;
</script>

<div class="surface divide-y divide-line">
  {#each clip.outputs as output (output.id)}
    <div class="flex flex-wrap items-center gap-3 p-3">
      <p class="w-24 text-title font-semibold">{output.label}</p>
      {#if scored}
        <span class="chip chip-accent">
          {output.engine ? engineName(output.engine) : 'Not revealed'}
        </span>
        <span class="chip {output.rank === 1 ? 'chip-success' : ''}">Rank {output.rank}</span>
        {#if output.severe}<span class="chip chip-danger">Severe defect</span>{/if}
        {#if output.same_picture === false}
          <span class="chip chip-danger">Another picture</span>
        {/if}
        {#if output.grade}
          <span class="chip {output.grade.flags.length ? 'chip-warn' : ''}">
            {gradeLabel(output.grade)}
          </span>
        {/if}
        <p class="min-w-0 flex-1 text-body break-words text-fg-2">{output.note}</p>
        {#if output.grade}
          <details class="w-full text-body text-fg-2">
            <summary class="cursor-pointer">Why this AI grade for {output.label}</summary>
            <ul class="mt-1 list-disc pl-5">
              {#each partLines(output.grade) as line (line)}<li>{line}</li>{/each}
            </ul>
          </details>
        {/if}
      {:else if draft[output.id]}
        <fieldset class="flex items-center gap-1">
          <legend class="sr-only">Rank of {output.label}, 1 is best</legend>
          {#each { length: clip.outputs.length }, i (i)}
            <label
              class="btn-sm cursor-pointer has-focus-visible:outline-2 has-focus-visible:outline-accent {draft[
                output.id
              ].rank ===
              i + 1
                ? 'btn-primary'
                : ''}"
            >
              <input
                type="radio"
                class="sr-only"
                name="rank-{output.id}"
                value={i + 1}
                bind:group={draft[output.id].rank}
                onchange={ondraft}
              />
              {i + 1}
            </label>
          {/each}
        </fieldset>
        {#if photo}
          <fieldset class="flex flex-wrap items-center gap-x-2 gap-y-1 text-body">
            <legend class="sr-only">{SAME} ({output.label})</legend>
            <span aria-hidden="true">{SAME}</span>
            {#each [{ word: 'Yes', same: true }, { word: 'No', same: false }] as answer (answer.word)}
              <label
                class="btn-sm cursor-pointer has-focus-visible:outline-2 has-focus-visible:outline-accent {draft[
                  output.id
                ].same_picture === answer.same
                  ? 'btn-primary'
                  : ''}"
              >
                <input
                  type="radio"
                  class="sr-only"
                  name="same-{output.id}"
                  value={answer.same}
                  bind:group={draft[output.id].same_picture}
                  onchange={ondraft}
                />
                {answer.word}
              </label>
            {/each}
          </fieldset>
        {/if}
        <label class="flex items-center gap-2 text-body">
          <input type="checkbox" bind:checked={draft[output.id].severe} onchange={ondraft} />
          Severe defect
        </label>
        <input
          class="input min-w-48 flex-1"
          maxlength="500"
          placeholder="Note"
          aria-label="Note on {output.label}"
          bind:value={draft[output.id].note}
          oninput={ondraft}
        />
      {/if}
    </div>
  {/each}
</div>
