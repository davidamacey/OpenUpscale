<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import { resolve } from '$app/paths';
  import NewRound from '#lib/components/judge/NewRound.svelte';
  import Results from '#lib/components/judge/Results.svelte';
  import EmptyState from '#lib/components/ui/EmptyState.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import FilterSelect from '#lib/components/ui/FilterSelect.svelte';
  import LoadMore from '#lib/components/ui/LoadMore.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import SearchBox from '#lib/components/ui/SearchBox.svelte';
  import Skeleton from '#lib/components/ui/Skeleton.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { labels } from '#lib/choices.js';
  import { formatDate } from '#lib/format.js';
  import { kindLabel, kindsOf } from '#lib/kinds.js';
  import { PagedList } from '#lib/pagedList.svelte.js';
  import { poll } from '#lib/poll.js';
  import { optionsStore, photoOptionsStore } from '#lib/stores/options.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import { UrlFilters } from '#lib/urlFilters.svelte.js';
  import type {
    Agreement,
    Engine,
    Preset,
    Profile,
    Result,
    RoundSummary,
    AnyKind,
  } from '#lib/api/types.js';

  const MEDIA = { video: 'Videos', photo: 'Photos' };
  const statuses = labels(optionsStore.all.round_statuses);
  const filters = new UrlFilters('/judge', {
    q: null,
    status: Object.keys(statuses),
    source_kind: null,
    media: Object.keys(MEDIA),
  });
  const kinds = $derived(
    labels([
      ...(filters.values.media === 'photo' ? [] : kindsOf('video')),
      ...(filters.values.media === 'video' ? [] : kindsOf('photo')),
    ])
  );
  const rounds = new PagedList<RoundSummary>(
    (cursor) => api.rounds(cursor, filters.values),
    (round) => round.id,
    {
      active: (round) => round.status === 'rendering',
      one: api.round,
    }
  );
  let engines = $state<Engine[]>([]);
  let results = $state<Result[]>([]);
  let agreement = $state<Agreement[]>([]);
  let profiles = $state<Profile[]>([]);
  let presets = $state<Preset[]>([]);
  let listError = $state('');
  let loaded = $state(false);
  let error = $state('');

  const TONE = {
    rendering: 'chip-warn',
    ready: 'chip-accent',
    scored: 'chip-success',
    failed: 'chip-danger',
    cancelled: '',
  };

  async function load() {
    error = '';
    try {
      const [e, r, p, a, s] = await Promise.all([
        api.engines(),
        api.results(),
        api.profiles(),
        api.agreement(),
        api.presets(),
        // Without them only the kinds of photos lack their words.
        photoOptionsStore.load(),
      ]);
      engines = e;
      results = r;
      profiles = p;
      agreement = a;
      presets = s;
      loaded = true;
    } catch (err) {
      error = errorText(err);
    }
  }

  async function choose(kind: AnyKind, engine: string) {
    try {
      const profile = await api.setProfile(kind, { engine, round_id: null });
      profiles = [...profiles.filter((p) => p.source_kind !== kind), profile];
      toast.success(`Saved the model for ${kindLabel(kind).toLowerCase()}`);
    } catch (err) {
      toast.error(errorText(err));
      // Emptied first, so that the select goes back to what the server holds.
      profiles = [];
      await load();
    }
  }

  onMount(() => void load());

  let listed = $state(false);
  // Another search begins again. After that a round being rendered becomes ready by itself; nothing else on
  // this page changes.
  $effect(() => {
    let ask = rounds.restart;
    void filters.values;
    return untrack(() =>
      poll(async () => {
        const now = ask;
        try {
          await now();
          ask = () => rounds.refresh();
          listed = true;
          listError = '';
        } catch (err) {
          listError = errorText(err);
          return true;
        }
        return rounds.active;
      }, 3000)
    );
  });
</script>

<PageShell title="Judge">
  <PageHeader
    title="Judge"
    description="Compare models without knowing which is which. Names appear once a round is saved."
  />

  {#if error}
    <ErrorState message={error} onretry={load} />
  {:else if !loaded}
    <Skeleton />
  {:else}
    <div class="space-y-6">
      <NewRound {engines} />

      <section class="space-y-3">
        <h2 class="text-title font-semibold">Rounds</h2>
        <div class="flex flex-wrap items-center gap-2" role="search">
          <SearchBox
            label="Search rounds and their files"
            value={filters.values.q ?? ''}
            onsearch={(text) => filters.set('q', text)}
          />
          <FilterSelect
            label="Videos or photos"
            all="Videos and photos"
            options={MEDIA}
            value={filters.values.media}
            onchange={(value) => filters.set('media', value)}
          />
          <FilterSelect
            label="Status"
            all="Any status"
            options={statuses}
            value={filters.values.status}
            onchange={(value) => filters.set('status', value)}
          />
          <FilterSelect
            label="Kind of source"
            all="Any kind"
            options={kinds}
            value={filters.values.source_kind}
            onchange={(value) => filters.set('source_kind', value)}
          />
        </div>
        {#if listError}<ErrorState message={listError} />{/if}
        {#if rounds.items.length}
          <ul class="surface divide-y divide-line">
            {#each rounds.items as round (round.id)}
              <li>
                <a
                  href={resolve('/judge/[id]', { id: round.id })}
                  class="flex min-h-11 flex-wrap items-center gap-2 px-3 py-2 hover:bg-surface-2"
                >
                  <span class="min-w-0 flex-1 basis-full text-body break-words sm:basis-0">
                    {round.name}
                  </span>
                  <span class="chip">{kindLabel(round.source_kind)}</span>
                  {#if round.held_out}<span class="chip">Held out</span>{/if}
                  <span class="chip {TONE[round.status]}">{statuses[round.status]}</span>
                  <span class="text-meta text-fg-3">{formatDate(round.created_at)}</span>
                </a>
              </li>
            {/each}
          </ul>
          <LoadMore list={rounds} />
        {:else if listed}
          <EmptyState icon="columns-2" title={filters.any ? 'Nothing matches' : 'No rounds yet'} />
        {/if}
      </section>

      <Results {results} {agreement} {profiles} {presets} {engines} onchoose={choose} />
    </div>
  {/if}
</PageShell>
