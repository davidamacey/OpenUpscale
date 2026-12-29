<script lang="ts">
  import { onMount } from 'svelte';
  import { resolve } from '$app/paths';
  import FileDetails from '#lib/components/media/FileDetails.svelte';
  import FolderPath from '#lib/components/media/FolderPath.svelte';
  import IndexStatus from '#lib/components/media/IndexStatus.svelte';
  import MediaList from '#lib/components/media/MediaList.svelte';
  import QueueForm from '#lib/components/media/QueueForm.svelte';
  import ViewSwitch from '#lib/components/media/ViewSwitch.svelte';
  import FoundJobs from '#lib/components/queue/FoundJobs.svelte';
  import QueueStrip from '#lib/components/queue/QueueStrip.svelte';
  import UploadPanel from '#lib/components/upload/UploadPanel.svelte';
  import EmptyState from '#lib/components/ui/EmptyState.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import FilterSelect from '#lib/components/ui/FilterSelect.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import PickBar from '#lib/components/ui/PickBar.svelte';
  import SearchBox from '#lib/components/ui/SearchBox.svelte';
  import SectionTabs from '#lib/components/ui/SectionTabs.svelte';
  import Segmented from '#lib/components/ui/Segmented.svelte';
  import Step from '#lib/components/ui/Step.svelte';
  import WorkPanel from '#lib/components/ui/WorkPanel.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { labels } from '#lib/choices.js';
  import { loadView, saveView, type MediaView } from '#lib/gallery.js';
  import { rememberSection } from '#lib/lastSection.js';
  import { basket } from '#lib/stores/basket.svelte.js';
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import { UrlFilters } from '#lib/urlFilters.svelte.js';
  import { FROM, UPLOADS, type From } from '#lib/upload/from.js';
  import type { Engine, MediaEntry, MediaHit, Preset, UploadSet } from '#lib/api/types.js';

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

  /** The steps after the pick, over the list on a phone. */
  let drawer = $state(false);
  let strip = $state<QueueStrip>();
  const address = new UrlFilters('/videos', { view: ['results'] });
  const results = $derived(address.values.view === 'results');
  const nameOf = (id: string) => engines.find((engine) => engine.id === id)?.name ?? id;
  const from = $derived<From>(root === UPLOADS ? 'upload' : 'folder');
  /** The upload that is open. */
  let upload = $state.raw<UploadSet | null>(null);
  const folderName = $derived(
    upload
      ? [upload.name, ...path.split('/').slice(1)].join('/')
      : [root, path].filter(Boolean).join('/')
  );
  const target = $derived(
    file ? (file.entry.title ?? file.entry.name) : `Every video in ${folderName}`
  );

  const resolutions = labels(optionsStore.all.resolutions);
  const FINISHED = { media: 'video', view: 'finished' };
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
  const searching = $derived(from === 'folder' && filters.any);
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

  function open(next: string) {
    path = next;
    file = null;
  }

  function turnTo(next: From) {
    root = next === 'upload' ? UPLOADS : (roots?.[0] ?? '');
    upload = null;
    open('');
  }

  async function openUpload(set: UploadSet) {
    root = UPLOADS;
    upload = set;
    open(set.path);
    if (set.ready !== 1) return;
    // A single video is what is wanted.
    try {
      const { items } = await api.browse(UPLOADS, set.path, null);
      if (path === set.path && items.length === 1 && !items[0].is_dir) {
        file = { root: UPLOADS, entry: items[0] };
      }
    } catch {
      // The list below says what is wrong.
    }
  }

  function onqueued() {
    void strip?.refresh();
    drawer = false;
    scrollTo({ top: 0 });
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
      root ||= found[0] ?? UPLOADS;
    } catch (err) {
      error = errorText(err);
    }
  }

  onMount(() => {
    rememberSection(localStorage, '/videos');
    void load();
  });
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
          bind:engines
          {preferred}
          bind:presets
          {onqueued}
        />
      {/snippet}
    </FileDetails>
  {/key}
{/snippet}

{#snippet videos()}
  {#key searching || `${root}/${path}`}
    <MediaList
      {source}
      empty={searching
        ? { title: 'Nothing matches', description: 'Try fewer words or another filter.' }
        : { title: 'Nothing here', description: 'This folder holds no videos.' }}
      {view}
      selected={chosen}
      onopen={open}
      onselect={(entry) => {
        file = { root: 'root' in entry ? String(entry.root) : root, entry };
        drawer = true;
      }}
    />
  {/key}
{/snippet}

<PageShell title="Videos">
  <PageHeader
    title="Videos"
    description="Pick one, choose how, look at a few seconds first, and queue."
  >
    {#snippet actions()}
      {#if basket.clips.length}
        <a href={resolve('/judge')} class="btn">
          Clips for the next round: {basket.clips.length}
        </a>
      {/if}
    {/snippet}
  </PageHeader>

  <SectionTabs path="/videos" {results} />
  <QueueStrip bind:this={strip} media="video" />

  {#if results}
    <div class="space-y-4">
      <FoundJobs
        filters={FINISHED}
        {nameOf}
        empty={{
          icon: 'film',
          title: 'No finished videos yet',
          description: 'Pick a video or a folder and queue it. Each appears here when it is done.',
        }}
      />
    </div>
  {:else if error}
    <ErrorState message={error} onretry={load} />
  {:else if roots}
    <div class="grid items-start gap-4 pb-20 lg:grid-cols-[minmax(0,1fr)_25rem] lg:pb-0">
      <Step number={1} title="Pick a video or a folder">
        <div class="max-w-sm">
          <Segmented label="Where from" hidden choices={FROM} bind:value={() => from, turnTo} />
        </div>
        {#if from === 'upload'}
          <UploadPanel
            media="video"
            opened={path}
            onopen={openUpload}
            onremoved={(set) => {
              if (upload?.id === set.id) turnTo('upload');
            }}
          >
            {#snippet children(set)}
              <div class="flex flex-wrap items-center gap-1">
                <FolderPath roots={[UPLOADS]} bind:root {path} base={set} onopen={open} />
                <div class="ml-auto"><ViewSwitch {view} onchange={show} /></div>
              </div>
              {@render videos()}
            {/snippet}
          </UploadPanel>
        {:else if !roots.length}
          <EmptyState
            icon="folder"
            title="No media folders"
            description="No media folder has anything in it. Set them in the .env file and start the app again. Videos are only ever read there."
          />
        {:else}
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
              <FolderPath {roots} bind:root {path} onopen={open} />
            {/if}
            <div class="ml-auto">
              <ViewSwitch {view} onchange={show} />
            </div>
          </div>
          {#if root}{@render videos()}{/if}
        {/if}
      </Step>

      <WorkPanel title={target} bind:open={drawer}>
        {#if file}
          {@render details(file)}
        {:else if searching}
          <EmptyState
            icon="film"
            title="Select a video"
            description="The options, a preview and the queue follow here."
          />
        {:else if !root || (from === 'upload' && !upload)}
          <EmptyState
            icon="film"
            title="No video yet"
            description="Upload one or pick one. The options, a preview and the queue follow here."
          />
        {:else}
          <p class="text-body text-fg-2">Select a video to see it, or queue the whole folder.</p>
          {#key root}
            <QueueForm {root} {path} bind:engines {preferred} bind:presets folder {onqueued} />
          {/key}
        {/if}
      </WorkPanel>
    </div>
    {#if file || (!searching && (upload || (from === 'folder' && root)))}
      <PickBar label="Chosen videos" text={target} onnext={() => (drawer = true)} />
    {/if}
  {/if}
</PageShell>
