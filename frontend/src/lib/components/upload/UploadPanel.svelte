<!-- Step 1 of Photos and Videos: files from this computer or phone, and the uploads that are there already. -->
<script lang="ts">
  import { onMount, type Snippet } from 'svelte';
  import DropArea from './DropArea.svelte';
  import UploadProgress from './UploadProgress.svelte';
  import UploadSets from './UploadSets.svelte';
  import EmptyState from '../ui/EmptyState.svelte';
  import ErrorState from '../ui/ErrorState.svelte';
  import Skeleton from '../ui/Skeleton.svelte';
  import { errorText } from '#lib/api/client.js';
  import { formatBytes } from '#lib/format.js';
  import { uploading } from '#lib/upload/uploading.svelte.js';
  import type { Media, UploadSet } from '#lib/api/types.js';

  let {
    media,
    opened,
    onopen,
    onremoved,
    children,
  }: {
    media: Media;
    /** The folder of the upload that is shown. */
    opened: string;
    /** `fresh`: it has just arrived. */
    onopen: (set: UploadSet, fresh: boolean) => void;
    onremoved: (set: UploadSet) => void;
    /** What is in the upload that is open. */
    children: Snippet<[UploadSet]>;
  } = $props();

  const work = $derived(uploading[media]);
  const things = $derived(media === 'photo' ? 'photos' : 'videos');
  const set = $derived(work.sets.find((one) => one.path === opened.split('/')[0]));
  const limits = $derived(work.limits);
  let failed = $state('');

  async function load() {
    failed = '';
    try {
      await work.load();
    } catch (err) {
      failed = errorText(err);
    }
  }

  $effect(() => {
    const fresh = work.finished;
    if (!fresh) return;
    work.finished = null;
    onopen(fresh, true);
  });

  onMount(() => void load());
</script>

{#if failed}
  <ErrorState message={failed} onretry={load} />
{:else if !limits}
  <Skeleton />
{:else}
  {#if limits.enabled}
    <DropArea {media} busy={work.adding} onfiles={(files) => void work.add(files)} />
    <p class="text-meta text-fg-3">
      Room for {formatBytes(limits.free_bytes)} more. Uploads are deleted {limits.keep_days}
      {limits.keep_days === 1 ? 'day' : 'days'} after their last use, results never.
      {#if limits.open_to_all}
        This page asks for no sign-in: whoever can open it can use what you upload.
      {/if}
    </p>
  {:else}
    <EmptyState
      icon="upload"
      title="Nothing can be uploaded now"
      description="{limits.reason?.replace(/^./, (first) =>
        first.toUpperCase()
      )}. You can still pick {things} from a mounted folder, under Folder."
    />
  {/if}
  {#if work.error}<ErrorState message={work.error} />{/if}
  {#if work.rows.length}<UploadProgress {media} />{/if}
  {#each work.unfinished as left (left.id)}
    {#if !work.broken.length || left.id !== work.current?.id}
      <p class="rounded-card border border-warn-line bg-warn-soft p-3 text-body" role="status">
        {left.receiving}
        {left.receiving === 1 ? 'file' : 'files'} of <strong>{left.name}</strong> did not arrive in full.
        Choose the same files again: only the rest is sent.
      </p>
    {/if}
  {/each}
  <UploadSets
    sets={work.sets}
    opened={set?.path ?? null}
    onopen={(one) => onopen(one, false)}
    onremove={async (one, results) => {
      await work.remove(one, results);
      onremoved(one);
    }}
  />
  {#if set?.ready}{@render children(set)}{/if}
{/if}
