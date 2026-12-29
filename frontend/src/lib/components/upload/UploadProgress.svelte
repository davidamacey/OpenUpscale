<!-- How far an upload is, what waits for the connection, and which files were refused. -->
<script lang="ts">
  import { formatBytes } from '#lib/format.js';
  import { uploading } from '#lib/upload/uploading.svelte.js';
  import type { Media } from '#lib/api/types.js';

  let { media }: { media: Media } = $props();

  /** More are only counted. */
  const NAMED = 20;

  const work = $derived(uploading[media]);
  const taken = $derived(work.rows.length - work.refused.length);
  const arrived = $derived(work.rows.filter((row) => row.state === 'arrived').length);
  const title = $derived(
    work.offline
      ? 'Waiting for the connection'
      : work.sending
        ? 'Uploading'
        : work.broken.length
          ? 'The upload broke off'
          : work.checking
            ? 'Checking the files'
            : taken
              ? 'Uploaded'
              : 'Nothing was taken'
  );
</script>

<section class="surface space-y-2 p-3" aria-label="Upload">
  <div class="flex flex-wrap items-center gap-x-3 gap-y-2">
    <p class="mr-auto text-body font-semibold" role="status">{title}</p>
    <p class="text-body text-fg-2">
      {arrived} of {taken}
      {taken === 1 ? 'file' : 'files'}, {formatBytes(work.sent)} of {formatBytes(work.bytes)}
    </p>
    {#if work.broken.length}
      <button type="button" class="btn-sm btn-primary" onclick={() => work.goOn()}>Go on</button>
    {/if}
    {#if work.sending || work.broken.length}
      <button type="button" class="btn-sm" onclick={() => work.stop()}>Cancel the rest</button>
    {/if}
  </div>
  <progress class="progress" aria-label="Uploaded" max={work.bytes || 1} value={work.sent}
  ></progress>
  {#if work.offline}
    <p class="text-body text-warn-text">It goes on by itself. Keep this page open.</p>
  {:else if work.sending}
    <p class="text-meta text-fg-3">
      Keep this page open. Other pages of the app can be used meanwhile.
    </p>
  {:else if work.broken.length}
    <p class="text-body text-warn-text">
      What has arrived is kept for a day: go on now, or choose the same files again later.
    </p>
  {/if}
  {#if work.refused.length}
    <div class="text-body">
      <p class="text-danger-text">
        {work.refused.length}
        {work.refused.length === 1 ? 'file was' : 'files were'} not taken:
      </p>
      <ul class="mt-1 max-h-48 space-y-1 overflow-y-auto">
        {#each work.refused.slice(0, NAMED) as row (row.key)}
          <li class="break-words text-fg-2">
            <span class="text-fg-1">{row.name}</span>: {row.note}
          </li>
        {/each}
      </ul>
      {#if work.refused.length > NAMED}
        <p class="text-meta text-fg-3">and {work.refused.length - NAMED} more</p>
      {/if}
    </div>
  {/if}
</section>
