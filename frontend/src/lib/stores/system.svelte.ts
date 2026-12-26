import { api } from '#lib/api/index.js';
import { errorText } from '#lib/api/client.js';
import { poll } from '#lib/poll.js';
import type { System } from '#lib/api/types.js';

class SystemStore {
  data = $state<System | null>(null);
  error = $state('');

  load = async (): Promise<boolean> => {
    try {
      this.data = await api.system();
      this.error = '';
    } catch (err) {
      this.error = errorText(err);
    }
    return true;
  };

  watch = () => poll(this.load, 10_000);
}

export const systemStore = new SystemStore();
