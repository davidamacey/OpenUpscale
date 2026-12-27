import { api } from '#lib/api/index.js';
import { errorText, http, onUnauthorized } from '#lib/api/client.js';
import type { Session } from '#lib/api/types.js';

/** Whether this browser may use the app. Without a passphrase or a gate it always may. */
class SessionStore {
  data = $state<Session | null>(null);
  /** The first answer has come, or the API could not be asked and the pages say so themselves. */
  settled = $state(false);

  get locked(): boolean {
    return this.data?.signed_in === false;
  }

  load = async (): Promise<void> => {
    try {
      this.data = await api.session();
    } finally {
      this.settled = true;
    }
  };

  /** Empty when signed in, else what to tell the person. */
  signIn = async (passphrase: string): Promise<string> => {
    try {
      await api.signIn(passphrase);
      await this.load();
      return this.locked
        ? 'This browser did not keep the sign-in. Allow cookies for this page.'
        : '';
    } catch (err) {
      return errorText(err);
    }
  };

  /** A session that ended while the page was open. */
  expired = (): void => {
    this.data = { mode: 'passphrase', signed_in: false, sign_out_url: null };
  };
}

export const sessionStore = new SessionStore();
onUnauthorized(http, sessionStore.expired);
