<!-- A few choices side by side, one of them chosen: radio buttons to the keyboard and to a screen reader. -->
<script lang="ts" generics="V extends string | number">
  let {
    label,
    choices,
    value = $bindable(),
    hidden = false,
  }: {
    label: string;
    choices: { value: V; label: string; supported?: boolean }[];
    value: V;
    /** The label is only read out. */
    hidden?: boolean;
  } = $props();

  const name = $props.id();
</script>

<fieldset>
  <legend class={hidden ? 'sr-only' : 'mb-1 text-meta text-fg-2'}>{label}</legend>
  <div class="inline-flex w-full rounded-control border border-line-strong bg-surface-0 p-0.5">
    {#each choices as choice (choice.value)}
      <label
        class="flex min-h-10 flex-1 cursor-pointer items-center justify-center rounded-control px-3 text-control has-focus-visible:outline-2 has-focus-visible:outline-accent md:min-h-8 {value ===
        choice.value
          ? 'bg-accent-fill text-white'
          : 'text-fg-2 hover:text-fg-1'}"
      >
        <input
          type="radio"
          class="sr-only"
          {name}
          value={choice.value}
          disabled={choice.supported === false}
          bind:group={value}
        />
        {choice.label}
      </label>
    {/each}
  </div>
</fieldset>
