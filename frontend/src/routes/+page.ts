import { redirect } from '@sveltejs/kit';
import { lastSection } from '#lib/lastSection.js';

export function load() {
  redirect(307, lastSection(localStorage));
}
