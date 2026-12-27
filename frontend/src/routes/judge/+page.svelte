<script lang="ts">
  import { onMount } from 'svelte';
  import { resolve } from '$app/paths';
  import NewRound from '#lib/components/judge/NewRound.svelte';
  import Results from '#lib/components/judge/Results.svelte';
  import EmptyState from '#lib/components/ui/EmptyState.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import LoadMore from '#lib/components/ui/LoadMore.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import Skeleton from '#lib/components/ui/Skeleton.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { SOURCE_KINDS } from '#lib/api/options.js';
  import { formatDate } from '#lib/format.js';
  import { PagedList } from '#lib/pagedList.svelte.js';
  import { poll } from '#lib/poll.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type {
    Agreement,
    Engine,
    Profile,
    Result,
    RoundSummary,
    SourceKind,
  } from '#lib/api/types.js';

  const rounds = new PagedList<RoundSummary>(api.rounds, (round) => round.id, {
    active: (round) => round.status === 'rendering',
    one: api.round,
  });
  let engines = $state<Engine[]>([]);
  let results = $state<Result[]>([]);
  let agreement = $state<Agreement[]>([]);
  let profiles = $state<Profile[]>([]);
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
      const [e, r, p, a] = await Promise.all([
        api.engines(),
        api.results(),
        api.profiles(),
        api.agreement(),
        rounds.refresh(),
      ]);
      engines = e;
      results = r;
      profiles = p;
      agreement = a;
      loaded = true;
    } catch (err) {
      error = errorText(err);
    }
  }

  async function choose(kind: SourceKind, engine: string) {
    try {
      const profile = await api.setProfile(kind, { engine, round_id: null });
      profiles = [...profiles.filter((p) => p.source_kind !== kind), profile];
      toast.success(`Saved the model for ${SOURCE_KINDS[kind].toLowerCase()}`);
    } catch (err) {
      toast.error(errorText(err));
      // Emptied first, so that the select goes back to what the server holds.
      profiles = [];
      await load();
    }
  }

  /** A round being rendered becomes ready by itself; nothing else on this page changes. */
  async function follow(): Promise<boolean> {
    await rounds.refresh();
    return rounds.active;
  }

  let stop = () => {};
  onMount(() => {
    let gone = false;
    void load().then(() => {
      if (!gone && rounds.active) stop = poll(follow, 3000);
    });
    return () => {
      gone = true;
      stop();
    };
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
                  <span class="chip">{SOURCE_KINDS[round.source_kind]}</span>
                  {#if round.held_out}<span class="chip">Held out</span>{/if}
                  <span class="chip {TONE[round.status]}">{round.status}</span>
                  <span class="text-meta text-fg-3">{formatDate(round.created_at)}</span>
                </a>
              </li>
            {/each}
          </ul>
          <LoadMore list={rounds} />
        {:else}
          <EmptyState icon="columns-2" title="No rounds yet" />
        {/if}
      </section>

      <Results {results} {agreement} {profiles} {engines} onchoose={choose} />
    </div>
  {/if}
</PageShell>
