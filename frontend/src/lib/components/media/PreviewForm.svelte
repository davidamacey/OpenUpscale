<!-- Asks for a few seconds with the settings of the queue form, and with up to two others kept beside them. -->
<script lang="ts">
  import { untrack } from 'svelte';
  import { goto } from '$app/navigation';
  import { resolve } from '$app/paths';
  import Icon from '../ui/Icon.svelte';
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

  const MOST = 3;
  const excerpt = untrack(() => {
    const start = Math.max(0, Math.min(duration * 0.2, duration - 8));
    return new Excerpt({ duration, min: 3, max: 15 }, formatTime(start), 8);
  });
  let kept = $state<{ name: string; setting: PreviewSetting }[]>([]);
  let busy = $state(false);

  const same = (a: PreviewSetting, b: PreviewSetting) => JSON.stringify(a) === JSON.stringify(b);
  const isKept = $derived(kept.some((k) => same(k.setting, setting)));

  async function ask(e: SubmitEvent) {
    e.preventDefault();
    if (excerpt.startS === null) return;
    busy = true;
    try {
      const settings = kept.map((k) => k.setting);
      const { id } = await api.createPreview({
        root,
        path,
        start_s: excerpt.startS,
        seconds: excerpt.seconds,
        settings: isKept ? settings : [...settings, setting],
      });
      await goto(resolve('/previews/[id]', { id }));
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }
</script>

<form class="space-y-2" onsubmit={ask}>
  <h3 class="text-body font-semibold">Preview a few seconds first</h3>
  <p class="text-meta text-fg-3">
    With the settings above, beside a plain resize and the original. It goes before the next video.
  </p>
  <ExcerptFields {excerpt} />
  {#if kept.length}
    <ul class="space-y-1" aria-label="Settings to compare">
      {#each kept as other, i (JSON.stringify(other.setting))}
        <li class="flex items-center gap-2 text-body">
          <span class="min-w-0 flex-1 break-words">{other.name}</span>
          <button
            type="button"
            class="btn-sm btn-icon"
            aria-label="Leave out {other.name}"
            onclick={() => kept.splice(i, 1)}
          >
            <Icon name="x" size={14} />
          </button>
        </li>
      {/each}
    </ul>
    {#if isKept}
      <p class="text-meta text-fg-2" role="status">
        Now change the settings above to what you want beside it.
      </p>
    {/if}
  {/if}
  <div class="flex flex-wrap gap-2">
    <button type="submit" class="btn" disabled={!installed || !excerpt.valid || busy}>
      <Icon name="play" /> Preview
    </button>
    {#if kept.length < MOST - 1}
      <button
        type="button"
        class="btn"
        disabled={!installed || isKept}
        onclick={() => kept.push({ name, setting })}
      >
        <Icon name="plus" /> Compare with other settings
      </button>
    {/if}
  </div>
</form>
