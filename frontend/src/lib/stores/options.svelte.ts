import { api } from '#lib/api/index.js';
import { errorText } from '#lib/api/client.js';
import type { Options } from '#lib/api/types.js';

/** Every fixed choice of the forms and its words, as the backend serves them. The layout loads it first. */
class OptionsStore {
  data = $state.raw<Options | null>(null);
  error = $state('');

  /** For the pages, which open once it is there. */
  get all(): Options {
    if (!this.data) throw new Error('the options are not loaded');
    return this.data;
  }

  load = async (): Promise<void> => {
    this.error = '';
    try {
      this.data = await api.options();
    } catch (err) {
      this.error = errorText(err);
    }
  };
}

export const optionsStore = new OptionsStore();
