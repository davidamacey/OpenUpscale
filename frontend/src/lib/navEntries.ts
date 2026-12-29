import type { RouteId } from '$app/types';
import type { IconName } from './components/ui/iconRegistry';

interface NavGroup {
  /** None for what the app is about. */
  label: string | null;
  items: {
    href: Exclude<RouteId, `${string}[id]`>;
    label: string;
    icon: IconName;
  }[];
}

export const NAV: NavGroup[] = [
  {
    label: null,
    items: [
      { href: '/videos', label: 'Videos', icon: 'film' },
      { href: '/photos', label: 'Photos', icon: 'image' },
    ],
  },
  {
    label: 'Work',
    items: [
      { href: '/queue', label: 'Queue', icon: 'list' },
      { href: '/judge', label: 'Judge', icon: 'columns-2' },
    ],
  },
  {
    label: 'System',
    items: [
      { href: '/models', label: 'Models', icon: 'cpu' },
      { href: '/settings', label: 'Settings', icon: 'settings' },
    ],
  },
];
