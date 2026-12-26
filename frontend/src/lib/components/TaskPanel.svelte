<!-- A background action with a log: start it, then follow it until it ends. -->
<script lang="ts">
  import { onMount } from 'svelte';
  import ErrorState from './ui/ErrorState.svelte';
  import Icon from './ui/Icon.svelte';
  import LogView from './LogView.svelte';
  import { errorText } from '#lib/api/client.js';
  import { poll } from '#lib/poll.js';
  import type { Task } from '#lib/api/types.js';
  import type { IconName } from './ui/iconRegistry';

  let {
    title,
    description,
    action,
    icon,
    load,
    start,
    ondone,
  }: {
    title: string;
    description: string;
    action: string;
    icon: IconName;
    load: () => Promise<Task>;
    start: () => Promise<Task>;
    ondone?: () => void;
  } = $props();

  let task = $state<Task | null>(null);
  let error = $state('');
  let stop = () => {};
  const busy = $derived(task?.status === 'queued' || task?.status === 'running');
  const TONE = { idle: '', queued: 'chip-warn', running: 'chip-warn', done: 'chip-success' };

  function follow() {
    stop();
    stop = poll(async () => {
      const was = task?.status;
      try {
        task = await load();
        error = '';
      } catch (err) {
        error = errorText(err);
        return true;
      }
      if (task.status === 'done' && (was === 'queued' || was === 'running')) ondone?.();
      return task.status === 'queued' || task.status === 'running';
    }, 2000);
  }

  async function begin() {
    try {
      task = await start();
      follow();
    } catch (err) {
      error = errorText(err);
    }
  }

  onMount(() => {
    follow();
    return () => stop();
  });
</script>

<section class="surface space-y-3 p-4">
  <div class="flex flex-wrap items-center gap-2">
    <h2 class="text-title font-semibold">{title}</h2>
    {#if task && task.status !== 'idle'}
      <span class="chip {task.status === 'failed' ? 'chip-danger' : TONE[task.status]}">
        {task.status}
      </span>
    {/if}
    <button type="button" class="btn btn-primary ml-auto" disabled={busy || !task} onclick={begin}>
      <Icon name={icon} />
      {action}
    </button>
  </div>
  <p class="max-w-prose text-body text-fg-2">{description}</p>
  {#if error}<ErrorState message={error} onretry={follow} />{/if}
  {#if task?.log}<LogView text={task.log} />{/if}
</section>
