<script lang="ts">
  import About from '#lib/components/settings/About.svelte';
  import PreferencesForm from '#lib/components/settings/PreferencesForm.svelte';
  import TaskPanel from '#lib/components/TaskPanel.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import Skeleton from '#lib/components/ui/Skeleton.svelte';
  import { api } from '#lib/api/index.js';
  import { formatMb } from '#lib/format.js';
  import { systemStore } from '#lib/stores/system.svelte.js';

  const PLEX = {
    off: { chip: '', text: 'Plex not set up' },
    connected: { chip: 'chip-success', text: 'Plex connected' },
    error: { chip: 'chip-danger', text: 'Plex not reachable' },
  };
  const GRADING = {
    off: { chip: '', text: 'Off' },
    'not-installed': { chip: 'chip-warn', text: 'Not downloaded' },
    ready: { chip: 'chip-success', text: 'On' },
  };
</script>

<PageShell title="Settings">
  <PageHeader title="Settings" description="Your preferences, and how this machine is set up." />
  <div class="space-y-4">
    <PreferencesForm />
    {#if systemStore.error}
      <ErrorState message={systemStore.error} onretry={systemStore.load} />
    {/if}
    {#if systemStore.data}
      {@const system = systemStore.data}
      <section class="surface space-y-2 p-4">
        <div class="flex items-center justify-between gap-2">
          <h2 class="text-title font-semibold">Graphics cards</h2>
          <span class="chip {system.worker_online ? 'chip-success' : 'chip-danger'}">
            Worker {system.worker_online ? 'online' : 'offline'}
          </span>
        </div>
        {#each system.gpus as gpu (gpu.index)}
          <div>
            <p class="text-body">
              {gpu.index}: {gpu.name}, {formatMb(gpu.memory_used_mb)} of
              {formatMb(gpu.memory_total_mb)} in use
            </p>
            <progress
              class="progress"
              aria-label="Memory of GPU {gpu.index}"
              max={gpu.memory_total_mb}
              value={gpu.memory_used_mb}
            ></progress>
          </div>
        {:else}
          <p class="text-body text-fg-2">No graphics card reported.</p>
        {/each}
        <p class="text-meta text-fg-3">
          Set in the .env file: <code>WORKER_GPU</code>, then restart.
        </p>
      </section>

      <TaskPanel
        title="Smoke test"
        description="Runs every installed model on a small generated clip on the worker's GPU."
        action="Run smoke test"
        icon="play"
        load={api.smoke}
        start={api.startSmoke}
      />

      <section class="surface overflow-x-auto p-4">
        <h2 class="mb-2 text-title font-semibold">Folders and space</h2>
        <table class="w-full text-left text-body">
          <thead class="text-meta text-fg-3">
            <tr><th class="py-1">Name</th><th>Path</th><th>Access</th><th>Free</th></tr>
          </thead>
          <tbody>
            {#each system.folders as folder (folder.name)}
              <tr class="border-t border-line">
                <td class="py-1 pr-3">{folder.name}</td>
                <td class="pr-3 break-all"><code>{folder.path}</code></td>
                <td class="pr-3">
                  {folder.writable ? 'Read and write' : 'Read only'}{folder.empty ? ', empty' : ''}
                </td>
                <td class="whitespace-nowrap">{folder.free_gb.toFixed(1)} GB</td>
              </tr>
            {/each}
          </tbody>
        </table>
        <p class="mt-2 text-meta text-fg-3">
          Set in the .env file: <code>MEDIA_TV</code>, <code>MEDIA_MOVIES</code>,
          <code>MEDIA_HOME</code>,
          <code>MEDIA_PICTURES</code>, <code>OUTPUT_DIR</code>, <code>WORK_DIR</code> and
          <code>MODEL_STORE_DIR</code>, then restart. An empty media folder is not shown on Videos.
        </p>
      </section>

      <h2 class="pt-2 text-title font-semibold">Connections</h2>
      <section class="surface space-y-2 p-4">
        <div class="flex items-center justify-between gap-2">
          <h3 class="text-title font-semibold">Plex</h3>
          <span class="chip {PLEX[system.plex].chip}">{PLEX[system.plex].text}</span>
        </div>
        <p class="text-body text-fg-2">
          Optional titles and artwork for the Videos page. Set PLEX_URL and PLEX_TOKEN in the .env
          file, then run scripts/make_secrets.sh, which keeps the token in a file of its own.
          Without Plex, a picture beside the video or a still frame is used.
        </p>
      </section>

      <section class="surface space-y-2 p-4">
        <div class="flex flex-wrap items-center gap-2">
          <h3 class="mr-auto text-title font-semibold">AI grade</h3>
          <span class="chip {GRADING[system.grading.status].chip}">
            {GRADING[system.grading.status].text}
          </span>
          <span class="chip {GRADING[system.grading.faces].chip}">
            Face check: {GRADING[system.grading.faces].text}
          </span>
        </div>
        <p class="text-body text-fg-2">
          Measures every version of a blind round against a plain resize, after the round is ready.
          Nothing of it is shown until you save your scores. Set AI_GRADE and AI_GRADE_FACES in the
          .env file, and fetch its models with Download the suggested ones on the Models page.
        </p>
      </section>

      <About {system} />
    {:else if !systemStore.error}
      <Skeleton />
    {/if}
  </div>
</PageShell>
