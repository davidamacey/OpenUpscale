<script lang="ts">
  import { onMount } from 'svelte';
  import { MediaQuery } from 'svelte/reactivity';
  import { resolve } from '$app/paths';
  import Modal from '#lib/components/Modal.svelte';
  import FileDetails from '#lib/components/media/FileDetails.svelte';
  import IndexStatus from '#lib/components/media/IndexStatus.svelte';
  import MediaList from '#lib/components/media/MediaList.svelte';
  import QueueForm from '#lib/components/media/QueueForm.svelte';
  import ViewSwitch from '#lib/components/media/ViewSwitch.svelte';
  import EmptyState from '#lib/components/ui/EmptyState.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import FilterSelect from '#lib/components/ui/FilterSelect.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import SearchBox from '#lib/components/ui/SearchBox.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { labels } from '#lib/choices.js';
  import { loadView, saveView, type MediaView } from '#lib/gallery.js';
  import { basket } from '#lib/stores/basket.svelte.js';
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import { UrlFilters } from '#lib/urlFilters.svelte.js';
  import type { Engine, MediaEntry, MediaHit, Preset } from '#lib/api/types.js';

  let roots = $state<string[] | null>(null);
  let engines = $state<Engine[]>([]);
  let presets = $state<Preset[]>([]);
  let preferred = $state<string | null>(null);
  let root = $state('');
  let path = $state('');
  /** The chosen video, and the media folder it is in. */
  let file = $state<{ root: string; entry: MediaEntry | MediaHit } | null>(null);
  let view = $state<MediaView>(loadView(localStorage));
  let error = $state('');

  /** Tailwind's `lg`: the details fit beside the list. */
  const wide = new MediaQuery('min-width: 64rem', true);

  const resolutions = labels(optionsStore.all.resolutions);
  const UPSCALED = { true: 'Has an upscale', false: 'Has none' };
  const filters = $derived(
    new UrlFilters('/videos', {
      q: null,
      root: roots ?? [],
      resolution: Object.keys(resolutions),
      upscaled: Object.keys(UPSCALED),
    })
  );
  let searched = $state(0);
  const searching = $derived(filters.any);
  const source = $derived.by(() => {
    const { values } = filters;
    const [folder, inside] = [root, path];
    void searched;
    return searching
      ? (cursor: string | null) => api.search(values, cursor)
      : (cursor: string | null) => api.browse(folder, inside, cursor);
  });
  const chosen = $derived(
    file && ('id' in file.entry ? file.entry.id : searching ? null : file.entry.path)
  );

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
      const [found, models, all, preferences] = await Promise.all([
        api.roots(),
        api.engines(),
        api.presets(),
        api.preferences(),
      ]);
      [roots, engines, presets] = [found, models, all];
      preferred = preferences.default_preset;
      root ||= found[0] ?? '';
    } catch (err) {
      error = errorText(err);
    }
  }

  onMount(() => void load());
</script>

{#snippet details({ root, entry }: { root: string; entry: MediaEntry | MediaHit })}
  {#key `${root}/${entry.path}`}
    <FileDetails {root} {entry}>
      {#snippet children(info)}
        <QueueForm
          {root}
          path={entry.path}
          show={'show' in entry ? entry.show : null}
          season={'season' in entry ? entry.season : null}
          lines={info.height}
          duration={info.duration_s}
          {engines}
          {preferred}
          bind:presets
        />
      {/snippet}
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
      description="No media folder has anything in it. Set them in the .env file and restart."
    />
  {:else if roots}
    <div class="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
      <div class="min-w-0 space-y-3">
        <div class="flex flex-wrap items-center gap-2" role="search">
          <SearchBox
            label="Search title, show, S07E03"
            value={filters.values.q ?? ''}
            onsearch={(text) => filters.set('q', text)}
          />
          <FilterSelect
            label="Type"
            all="All types"
            options={Object.fromEntries(roots.map((name) => [name, name]))}
            value={filters.values.root}
            onchange={(value) => filters.set('root', value)}
          />
          <FilterSelect
            label="Resolution"
            all="Any resolution"
            options={resolutions}
            value={filters.values.resolution}
            onchange={(value) => filters.set('resolution', value)}
          />
          <FilterSelect
            label="Upscales"
            all="With or without upscale"
            options={UPSCALED}
            value={filters.values.upscaled}
            onchange={(value) => filters.set('upscaled', value)}
          />
        </div>
        <IndexStatus onfinished={() => (searched += 1)} />
        <div class="flex flex-wrap items-center gap-1">
          {#if !searching}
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
          {/if}
          <div class="ml-auto">
            <ViewSwitch {view} onchange={show} />
          </div>
        </div>
        {#if root}
          {#key searching || `${root}/${path}`}
            <MediaList
              {source}
              empty={searching
                ? { title: 'Nothing matches', description: 'Try fewer words or another filter.' }
                : { title: 'Nothing here', description: 'This folder holds no videos.' }}
              {view}
              selected={chosen}
              onopen={open}
              onselect={(entry) =>
                (file = { root: 'root' in entry ? String(entry.root) : root, entry })}
            />
          {/key}
        {/if}
      </div>

      <aside class="surface space-y-4 p-4 lg:sticky lg:top-4">
        {#if file && wide.current}
          {@render details(file)}
        {:else if searching}
          <p class="text-body text-fg-2">Select a video to see it.</p>
        {:else}
          <p class="text-body text-fg-2">Select a video to see it, or queue the whole folder.</p>
          {#key root}
            <QueueForm {root} {path} {engines} {preferred} bind:presets folder />
          {/key}
        {/if}
      </aside>
    </div>
  {/if}
</PageShell>

{#if file && !wide.current}
  <Modal title={file.entry.title ?? file.entry.name} side onclose={() => (file = null)}>
    <div class="space-y-4">{@render details(file)}</div>
  </Modal>
{/if}
