<!-- Asks for a few seconds of a video with the settings of the queue form, or with several. -->
<script lang="ts">
  import { untrack } from 'svelte';
  import { goto } from '$app/navigation';
  import { resolve } from '$app/paths';
  import CompareSettings from './CompareSettings.svelte';
  import ExcerptFields from './ExcerptFields.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { Excerpt } from '#lib/excerpt.svelte.js';
  import { formatTime } from '#lib/format.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { PreviewSetting } from '#lib/api/types.js';

  let {
    root,
    path,
    duration,
    setting,
    name,
    installed,
  }: {
    root: string;
    path: string;
    duration: number;
    /** What the queue form is set to now, and how to call it. */
    setting: PreviewSetting;
    name: string;
    installed: boolean;
  } = $props();

  const excerpt = untrack(() => {
    const start = Math.max(0, Math.min(duration * 0.2, duration - 8));
    return new Excerpt({ duration, min: 3, max: 15 }, formatTime(start), 8);
  });
  let busy = $state(false);

  async function ask(settings: PreviewSetting[]) {
    if (excerpt.startS === null) return;
    busy = true;
    try {
      const { id } = await api.createPreview({
        root,
        path,
        start_s: excerpt.startS,
        seconds: excerpt.seconds,
        settings,
      });
      await goto(resolve('/previews/[id]', { id }));
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }
</script>

<div class="space-y-2">
  <h3 class="text-body font-semibold">Preview a few seconds first</h3>
  <p class="text-meta text-fg-3">
    With the settings above, beside a plain resize and the original. It goes before the next video.
  </p>
  <ExcerptFields {excerpt} />
  <CompareSettings {setting} {name} {installed} ready={excerpt.valid && !busy} onask={ask} />
</div>
