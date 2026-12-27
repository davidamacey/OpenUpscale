<script lang="ts">
  let {
    label,
    all,
    options,
    value,
    onchange,
  }: {
    label: string;
    /** The first choice, which filters nothing. */
    all: string;
    options: Record<string, string>;
    value: string | undefined;
    onchange: (value: string) => void;
  } = $props();
</script>

<select
  class="select w-auto"
  aria-label={label}
  value={value ?? ''}
  onchange={(e) => onchange(e.currentTarget.value)}
>
  <option value="">{all}</option>
  {#each Object.entries(options) as [name, text] (name)}
    <option value={name}>{text}</option>
  {/each}
</select>
