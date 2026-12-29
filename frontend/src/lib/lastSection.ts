const KEY = 'openupscale:section';
const SECTIONS = ['/videos', '/photos'] as const;
type Section = (typeof SECTIONS)[number];

/** Where the app opens: Videos or Photos, whichever was used last. */
export function lastSection(storage: Pick<Storage, 'getItem'>): Section {
  let last: string | null = null;
  try {
    last = storage.getItem(KEY);
  } catch {
    // A blocked storage only loses the choice.
  }
  return SECTIONS.find((section) => section === last) ?? '/videos';
}

export function rememberSection(storage: Pick<Storage, 'setItem'>, section: Section): void {
  try {
    storage.setItem(KEY, section);
  } catch {
    // As above.
  }
}
