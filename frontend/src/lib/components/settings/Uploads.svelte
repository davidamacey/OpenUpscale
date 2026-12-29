<!-- Whether people can upload, how much there is, and all of it to delete. -->
<script lang="ts">
  import { onMount } from 'svelte';
  import UploadSets from '../upload/UploadSets.svelte';
  import ErrorState from '../ui/ErrorState.svelte';
  import LoadMore from '../ui/LoadMore.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { formatBytes } from '#lib/format.js';
  import { PagedList } from '#lib/pagedList.svelte.js';
  import type { UploadLimits, UploadSet } from '#lib/api/types.js';

  let limits = $state.raw<UploadLimits | null>(null);
  let error = $state('');
  const list = new PagedList<UploadSet>(
    (cursor) => api.uploads(null, cursor),
    (set) => set.id
  );

  async function load() {
    error = '';
    try {
      [limits] = await Promise.all([api.uploadLimits(), list.reload()]);
    } catch (err) {
      error = errorText(err);
    }
  }

  onMount(() => void load());
</script>

<section class="surface space-y-3 p-4" aria-label="Uploads">
  <div class="flex flex-wrap items-center gap-2">
    <h2 class="mr-auto text-title font-semibold">Uploads</h2>
    {#if limits}
      <span class="chip {limits.enabled ? 'chip-success' : 'chip-warn'}">
        {limits.enabled ? 'On' : 'Nothing can be uploaded'}
      </span>
    {/if}
  </div>
  {#if error}
    <ErrorState message={error} onretry={load} />
  {:else if limits}
    {#if limits.reason}<p class="text-body text-warn-text">Why: {limits.reason}.</p>{/if}
    <p class="text-body text-fg-2">
      {formatBytes(limits.used_bytes)} of {formatBytes(limits.max_total_bytes)} are used. Each upload
      is deleted {limits.keep_days}
      {limits.keep_days === 1 ? 'day' : 'days'} after its last use, never while a job, a preview or a
      blind round needs it. Results stay until you delete them.
    </p>
    <UploadSets
      sets={list.items}
      onremove={async (set, results) => {
        await api.deleteUpload(set.id, results);
        await load();
      }}
    />
    <LoadMore {list} />
    <p class="text-meta text-fg-3">
      Set in the .env file: <code>UPLOADS</code> (on or off), <code>UPLOAD_MAX_TOTAL_GB</code>,
      <code>UPLOAD_KEEP_DAYS</code> and <code>UPLOAD_DIR</code>, then restart.
      {#if limits.open_to_all}
        This page asks for no sign-in: scripts/set_passphrase.sh turns one on.
      {/if}
    </p>
  {/if}
</section>
