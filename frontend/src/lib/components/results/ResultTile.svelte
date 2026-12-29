<!-- A finished photo, and the way to its comparison. -->
<script lang="ts">
  import { resolve } from '$app/paths';
  import MediaPicture from '../media/MediaPicture.svelte';
  import { formatBytes } from '#lib/format.js';
  import { photoSource } from '#lib/photoSource.js';
  import type { JobSummary } from '#lib/api/types.js';

  let { job }: { job: JobSummary } = $props();

  // The picture of the source is there already, and looks the same at this size.
  const entry = $derived(photoSource(job.source).entry);
</script>

<a
  href={resolve('/photos/results/[id]', { id: job.id })}
  class="block rounded-card border border-line bg-surface-1 p-1.5 hover:bg-surface-2"
  title={job.source}
>
  <MediaPicture {entry} photo />
  <span class="mt-1 block truncate px-0.5 text-meta">{entry.name}</span>
  <span class="block truncate px-0.5 text-caption text-fg-3">
    {[job.scale && `${job.scale}x`, job.output_bytes && formatBytes(job.output_bytes)]
      .filter(Boolean)
      .join(', ')}
  </span>
</a>
