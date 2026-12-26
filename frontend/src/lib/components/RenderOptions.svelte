<!-- Output height and motion handling, as both rounds and jobs take them. -->
<script lang="ts">
  import { HEIGHTS, MOTIONS, motions } from '#lib/api/options.js';
  import type { Height, Motion } from '#lib/api/types.js';

  let { height = $bindable(), motion = $bindable() }: { height: Height; motion: Motion } = $props();
</script>

<label class="block text-meta text-fg-2">
  Output height
  <select class="select mt-1 w-full" bind:value={height}>
    {#each HEIGHTS as value (value)}
      <option {value}>{value}p</option>
    {/each}
  </select>
</label>
<label class="block text-meta text-fg-2">
  Motion
  <select class="select mt-1 w-full" bind:value={motion}>
    {#each motions as value (value)}
      <option {value}>{MOTIONS[value]}</option>
    {/each}
  </select>
</label>
