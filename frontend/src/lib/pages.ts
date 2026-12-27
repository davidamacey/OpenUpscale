/** Laying the pages of a list together. Every item is on the list once, known by its ID. */
type Id<T> = (item: T) => string;

export const idsOf = <T>(items: T[], id: Id<T>): Set<string> => new Set(items.map(id));

/** An older page under the list. */
export function append<T>(items: T[], page: T[], id: Id<T>): T[] {
  const known = idsOf(items, id);
  return [...items, ...page.filter((item) => !known.has(id(item)))];
}

/** Fresh items over the list: known ones are replaced in place, new ones go first. */
export function overlay<T>(items: T[], fresh: T[], id: Id<T>): T[] {
  const byId = new Map(fresh.map((item) => [id(item), item]));
  const known = idsOf(items, id);
  return [
    ...fresh.filter((item) => !known.has(id(item))),
    ...items.map((item) => byId.get(id(item)) ?? item),
  ];
}
