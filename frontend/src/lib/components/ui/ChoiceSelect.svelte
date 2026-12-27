<!-- A labelled select over choices of the API, with the help of the chosen one below it. -->
<script lang="ts" generics="V extends string | number">
  import type { Choice } from '#lib/api/types.js';

  let {
    label,
    choices,
    value = $bindable(),
    help = false,
  }: { label: string; choices: Choice<V>[]; value: V; help?: boolean } = $props();

  const id = $props.id();
  const chosen = $derived(choices.find((choice) => choice.value === value));
</script>

<div>
  <label class="block text-meta text-fg-2">
    {label}
    <select
      class="select mt-1 w-full"
      bind:value
      aria-describedby={help && chosen?.help ? id : undefined}
    >
      {#each choices as choice (choice.value)}
        <option value={choice.value} disabled={!choice.supported}>
          {choice.label}{choice.reason ? ` (${choice.reason})` : ''}
        </option>
      {/each}
    </select>
  </label>
  {#if help && chosen?.help}<p {id} class="mt-1 text-meta text-fg-3">{chosen.help}</p>{/if}
</div>
