<!-- Output height and motion handling, as both rounds and jobs take them. -->
<script lang="ts">
  import ChoiceSelect from './ui/ChoiceSelect.svelte';
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import type { Height, Motion } from '#lib/api/types.js';

  let { height = $bindable(), motion = $bindable() }: { height: Height; motion: Motion } = $props();
</script>

<ChoiceSelect label="Output height" choices={optionsStore.all.heights} bind:value={height} />
<ChoiceSelect label="Motion" choices={optionsStore.all.motions} bind:value={motion} />
