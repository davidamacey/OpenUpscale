import { api } from '#lib/api/index.js';
import { errorText } from '#lib/api/client.js';

/** Fixed choices of the forms and their words, as the backend serves them. */
class OptionsStore<T> {
  data = $state.raw<T | null>(null);
  error = $state('');
  #ask: () => Promise<T>;

  constructor(ask: () => Promise<T>) {
    this.#ask = ask;
  }

  /** For what opens only once they are there. */
  get all(): T {
    if (!this.data) throw new Error('the options are not loaded');
    return this.data;
  }

  load = async (): Promise<void> => {
    this.error = '';
    try {
      this.data = await this.#ask();
    } catch (err) {
      this.error = errorText(err);
    }
  };
}

/** The layout loads them before any page. */
export const optionsStore = new OptionsStore(api.options);
/** Each page that shows photos asks for these, since the model of a kind changes with what is judged best. */
export const photoOptionsStore = new OptionsStore(api.photoOptions);
