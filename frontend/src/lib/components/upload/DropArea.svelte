<!-- Files or a folder from this computer or phone: chosen, or dropped here. -->
<script lang="ts">
  import Icon from '../ui/Icon.svelte';
  import { fromDrop, fromInput, type Chosen } from '#lib/upload/files.js';
  import type { Media } from '#lib/api/types.js';

  let {
    media,
    busy,
    onfiles,
  }: { media: Media; busy: boolean; onfiles: (files: Chosen[]) => void } = $props();

  const things = $derived(media === 'photo' ? 'photos' : 'videos');
  // A phone opens its photos for these. The api says which it takes. Browsers know few of the endings of old videos.
  const ACCEPT = {
    photo: 'image/*',
    video:
      'video/*,.avi,.mkv,.mp4,.m4v,.mov,.mpg,.mpeg,.ts,.wmv,.vob,.3gp,.mts,.m2ts,.dv,.mod,.tod,.flv,.asf,.webm,.m2v',
  };
  const folders = 'webkitdirectory' in HTMLInputElement.prototype;

  let over = $state(false);

  function take(e: Event & { currentTarget: HTMLInputElement }) {
    onfiles(fromInput(e.currentTarget.files));
    // The same files can be chosen again.
    e.currentTarget.value = '';
  }

  async function drop(e: DragEvent) {
    e.preventDefault();
    over = false;
    if (e.dataTransfer && !busy) onfiles(await fromDrop(e.dataTransfer));
  }
</script>

<div
  role="group"
  aria-label="Upload {things}"
  class="flex flex-col items-center gap-3 rounded-card border border-dashed px-4 py-6 text-center {over
    ? 'border-accent bg-accent-soft'
    : 'border-line-strong'}"
  ondragover={(e) => {
    e.preventDefault();
    over = true;
  }}
  ondragleave={() => (over = false)}
  ondrop={drop}
>
  <Icon name="upload" size={28} class="text-fg-3" />
  <p class="hidden text-body text-fg-2 md:block">Drop {things} or a folder here, or</p>
  <div class="flex flex-wrap justify-center gap-2">
    <label class="btn btn-primary file-target cursor-pointer" aria-disabled={busy}>
      Choose {things}
      <input
        type="file"
        class="sr-only"
        multiple
        accept={ACCEPT[media]}
        disabled={busy}
        onchange={take}
      />
    </label>
    {#if folders}
      <label class="btn file-target cursor-pointer" aria-disabled={busy}>
        Choose a folder
        <input
          type="file"
          class="sr-only"
          webkitdirectory
          multiple
          disabled={busy}
          onchange={take}
        />
      </label>
    {/if}
  </div>
</div>
