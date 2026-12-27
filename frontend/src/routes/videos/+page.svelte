<script lang="ts">
  import { onMount } from 'svelte';
  import { MediaQuery } from 'svelte/reactivity';
  import { resolve } from '$app/paths';
  import Modal from '#lib/components/Modal.svelte';
  import FileDetails from '#lib/components/media/FileDetails.svelte';
  import MediaList from '#lib/components/media/MediaList.svelte';
  import QueueForm from '#lib/components/media/QueueForm.svelte';
  import ViewSwitch from '#lib/components/media/ViewSwitch.svelte';
  import EmptyState from '#lib/components/ui/EmptyState.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { loadView, saveView, type MediaView } from '#lib/gallery.js';
  import { basket } from '#lib/stores/basket.svelte.js';
  import type { Engine, MediaEntry, Profile } from '#lib/api/types.js';

  let roots = $state<string[] | null>(null);
  let engines = $state<Engine[]>([]);
  let profiles = $state<Profile[]>([]);
  let root = $state('');
  let path = $state('');
  let file = $state<MediaEntry | null>(null);
  let view = $state<MediaView>(loadView(localStorage));
  let error = $state('');

  /** Tailwind's `lg`: the details fit beside the list. */
  const wide = new MediaQuery('min-width: 64rem', true);

  const crumbs = $derived(
    path
      .split('/')
      .filter(Boolean)
      .map((name, i, all) => ({ name, path: all.slice(0, i + 1).join('/') }))
  );

  function open(next: string) {
    path = next;
    file = null;
  }

  function show(next: MediaView) {
    view = next;
    saveView(localStorage, next);
  }

  async function load() {
    error = '';
    try {
      [roots, engines, profiles] = await Promise.all([api.roots(), api.engines(), api.profiles()]);
      root ||= roots[0] ?? '';
    } catch (err) {
      error = errorText(err);
    }
  }

  onMount(() => void load());
</script>

{#snippet details(entry: MediaEntry)}
  {#key `${root}/${entry.path}`}
    <FileDetails {root} {entry}>
      <QueueForm {root} path={entry.path} {engines} {profiles} />
    </FileDetails>
  {/key}
{/snippet}

<PageShell title="Videos">
  <PageHeader title="Videos" description="The mounted folders. Sources are only ever read.">
    {#snippet actions()}
      <a href={resolve('/judge')} class="btn">Clips for the next round: {basket.clips.length}</a>
    {/snippet}
  </PageHeader>

  {#if error}
    <ErrorState message={error} onretry={load} />
  {:else if roots && !roots.length}
    <EmptyState
      icon="folder"
      title="No media folders"
      description="Set the media folders in the .env file and restart."
    />
  {:else if roots}
    <div class="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
      <div class="min-w-0 space-y-3">
        <div class="flex flex-wrap items-center gap-1">
          <select
            class="select w-auto"
            aria-label="Media folder"
            bind:value={root}
            onchange={() => open('')}
          >
            {#each roots as name (name)}
              <option value={name}>{name}</option>
            {/each}
          </select>
          <button type="button" class="btn-sm btn-ghost" onclick={() => open('')}>Top</button>
          {#each crumbs as crumb (crumb.path)}
            <span class="text-fg-3" aria-hidden="true">/</span>
            <button type="button" class="btn-sm btn-ghost" onclick={() => open(crumb.path)}>
              {crumb.name}
            </button>
          {/each}
          <div class="ml-auto">
            <ViewSwitch {view} onchange={show} />
          </div>
        </div>
        {#if root}
          {#key `${root}/${path}`}
            <MediaList
              {root}
              {path}
              {view}
              selected={file?.path ?? null}
              onopen={open}
              onselect={(entry) => (file = entry)}
            />
          {/key}
        {/if}
      </div>

      <aside class="surface space-y-4 p-4 lg:sticky lg:top-4">
        {#if file && wide.current}
          {@render details(file)}
        {:else}
          <p class="text-body text-fg-2">Select a video to see it, or queue the whole folder.</p>
          <QueueForm {root} {path} {engines} {profiles} folder />
        {/if}
      </aside>
    </div>
  {/if}
</PageShell>

{#if file && !wide.current}
  <Modal title={file.title ?? file.name} side onclose={() => (file = null)}>
    <div class="space-y-4">{@render details(file)}</div>
  </Modal>
{/if}
