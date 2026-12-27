/** The filters of a list as the address holds them; the names are the API's query parameters. */
export type Choices = Record<string, readonly string[] | null>;
export type Filters<C extends Choices> = Partial<Record<Extract<keyof C, string>, string>>;

/** The API's own bound on a search. */
export const MAX_QUERY = 200;

/** Only what the list knows: `null` is free text, anything else is one of a few choices. */
export function readFilters<C extends Choices>(
  params: Pick<URLSearchParams, 'get'>,
  known: C
): Filters<C> {
  const found = Object.entries(known).flatMap(([name, choices]) => {
    const value = (params.get(name) ?? '').trim().slice(0, MAX_QUERY);
    return value && (choices === null || choices.includes(value)) ? [[name, value]] : [];
  });
  return Object.fromEntries(found) as Filters<C>;
}

/** The query part of an address with one filter changed; an empty value takes it away. */
export function withFilter(search: string, name: string, value: string): '' | `?${string}` {
  const params = new URLSearchParams(search);
  if (value) params.set(name, value);
  else params.delete(name);
  return params.size ? `?${params}` : '';
}
