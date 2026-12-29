<!-- Asks for a part of one photo with the options above, or with several. -->
<script lang="ts">
  import { goto } from '$app/navigation';
  import { resolve } from '$app/paths';
  import CompareSettings, { type Kept } from '../media/CompareSettings.svelte';
  import Icon from '../ui/Icon.svelte';
  import AreaPicker from './AreaPicker.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { areaAt } from '#lib/photoArea.js';
  import { photoBasket } from '#lib/stores/basket.svelte.js';
  import { photoWork as work, type Picked } from '#lib/stores/photoWork.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { PhotoInfo, PhotoRecipe, PhotoScale } from '#lib/api/types.js';

  let {
    picked,
    info,
    recipe,
    name,
    installed,
  }: {
    picked: Picked;
    info: PhotoInfo;
    recipe: PhotoRecipe;
    /** How to call these options. */
    name: string;
    installed: boolean;
  } = $props();

  let kept = $state.raw<Kept<PhotoRecipe>[]>([]);
  let busy = $state(false);
  /** All versions show the same part, so the largest decides how much of it fits. */
  const scale = $derived(
    Math.max(recipe.scale, ...kept.map(({ setting }) => setting.scale)) as PhotoScale
  );
  const area = $derived(areaAt(info, scale, work.centre));
  const file = $derived({ root: picked.root, path: picked.entry.path });

  async function ask(settings: PhotoRecipe[]) {
    busy = true;
    try {
      const { id } = await api.previewPhoto({ ...file, area, settings });
      await goto(resolve('/previews/[id]', { id }));
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }

  function addToRound() {
    const error = photoBasket.add({ ...file, area });
    if (error) toast.error(error);
    else toast.success('Added this part to the round');
  }
</script>

<AreaPicker
  src={picked.entry.thumb_url}
  photo={info}
  {area}
  onmove={(centre) => (work.centre = centre)}
/>
<CompareSettings
  setting={$state.snapshot(recipe)}
  {name}
  {installed}
  ready={!busy}
  bind:kept
  onask={ask}
/>
<button type="button" class="btn-sm btn-ghost" onclick={addToRound}>
  <Icon name="plus" size={14} /> Add this part to a blind round
</button>
