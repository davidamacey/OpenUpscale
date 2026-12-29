import { api } from '#lib/api/index.js';
import { errorText } from '#lib/api/client.js';
import { poll } from '#lib/poll.js';
import type { Media, UploadFile, UploadLimits, UploadSet } from '#lib/api/types.js';
import { nameOf, signOf, bySign, type Chosen } from './files';
import { createSender, type Sender } from './sender';

type State = 'waiting' | 'sending' | 'offline' | 'arrived' | 'refused' | 'broken';

/** One file on its way. */
class Row {
  sent = $state(0);
  state = $state<State>('waiting');
  note = $state('');

  constructor(
    readonly key: string,
    readonly name: string,
    readonly bytes: number
  ) {}
}

const LIVE: State[] = ['waiting', 'sending', 'offline'];

/** What is uploaded of one medium. It goes on while other pages are open. */
class Uploading {
  limits = $state.raw<UploadLimits | null>(null);
  /** The newest uploads the api has. */
  sets = $state.raw<UploadSet[]>([]);
  /** The upload that is going on, or was last. */
  current = $state.raw<UploadSet | null>(null);
  rows = $state.raw<Row[]>([]);
  /** Has all of its files, and nobody has looked at it yet. */
  finished = $state.raw<UploadSet | null>(null);
  error = $state('');
  adding = $state(false);

  readonly sending = $derived(this.rows.some((row) => LIVE.includes(row.state)));
  readonly offline = $derived(
    this.sending &&
      !this.rows.some((row) => row.state === 'sending') &&
      this.rows.some((row) => row.state === 'offline')
  );
  readonly checking = $derived(!this.sending && (this.current?.checking ?? 0) > 0);
  readonly refused = $derived(this.rows.filter((row) => row.state === 'refused'));
  readonly broken = $derived(this.rows.filter((row) => row.state === 'broken'));
  readonly bytes = $derived(
    this.rows.reduce((sum, row) => sum + (row.state === 'refused' ? 0 : row.bytes), 0)
  );
  readonly sent = $derived(
    this.rows.reduce((sum, row) => sum + (row.state === 'refused' ? 0 : row.sent), 0)
  );
  /** Those that broke off, whose rest can still be sent. */
  readonly unfinished = $derived(
    this.sets.filter((set) => set.receiving > 0 && !(this.sending && set.id === this.current?.id))
  );

  #media: Media;
  #sender: Sender | null = null;
  #byKey = new Map<string, Row>();
  #signs = new Set<string>();
  #stop: (() => void) | null = null;

  constructor(media: Media) {
    this.#media = media;
  }

  load = async (): Promise<void> => {
    const [limits, page] = await Promise.all([api.uploadLimits(), api.uploads(this.#media, null)]);
    [this.limits, this.sets] = [limits, page.items];
  };

  async add(chosen: Chosen[]): Promise<void> {
    if (!chosen.length || this.adding) return;
    this.error = '';
    this.adding = true;
    try {
      await this.load();
      await this.#start(chosen);
    } catch (err) {
      this.error = errorText(err);
    } finally {
      this.adding = false;
    }
  }

  async #start(chosen: Chosen[]): Promise<void> {
    const limits = this.limits!;
    if (chosen.length > limits.max_files) {
      throw new Error(
        `One upload has at most ${limits.max_files.toLocaleString()} files, and these are ${chosen.length.toLocaleString()}. Choose fewer at a time.`
      );
    }
    let set = this.sending ? this.current : null;
    let known = new Map<string, UploadFile>();
    if (!set) {
      ({ set, known } = await this.#brokenOff(chosen));
      set ??= await api.createUpload({
        media: this.#media,
        name: nameOf(chosen),
        files: chosen.length,
        bytes: Math.max(
          1,
          chosen.reduce((sum, { file }) => sum + file.size, 0)
        ),
      });
      [this.rows, this.current] = [[], set];
      this.#byKey.clear();
      this.#signs.clear();
    }
    this.#sender ??= this.#makeSender(limits);
    const added: Row[] = [];
    for (const one of chosen) {
      const before = known.get(signOf(one));
      if (this.#signs.has(signOf(one)) || (before && before.status !== 'receiving')) continue;
      const key = this.#sender.add(one, set.id, before?.url ?? null);
      if (!key) continue;
      const row = new Row(key, one.path, one.file.size);
      row.sent = before?.received ?? 0;
      this.#signs.add(signOf(one));
      this.#byKey.set(key, row);
      added.push(row);
    }
    this.rows = [...this.rows, ...added];
    this.#hold(true);
    if (!added.length) this.#settled();
  }

  /** The upload that some of these belong to already: only the rest is sent. */
  async #brokenOff(
    chosen: Chosen[]
  ): Promise<{ set: UploadSet | null; known: Map<string, UploadFile> }> {
    for (const set of this.sets.filter(({ receiving }) => receiving > 0)) {
      const files: UploadFile[] = [];
      let cursor: string | null = null;
      do {
        const page = await api.uploadFiles(set.id, { cursor, limit: 500 });
        files.push(...page.items);
        cursor = page.next_cursor;
      } while (cursor);
      const known = bySign(files);
      if (chosen.some((one) => known.get(signOf(one))?.status === 'receiving')) {
        return { set, known };
      }
    }
    return { set: null, known: new Map() };
  }

  #makeSender(limits: UploadLimits): Sender {
    const change = (
      key: string,
      state: State,
      changed: Partial<Pick<Row, 'sent' | 'note'>> = {}
    ) => {
      const row = this.#byKey.get(key);
      if (row) Object.assign(row, { state, ...changed });
      if (!this.sending) this.#settled();
    };
    return createSender(limits, {
      onsent: (key, sent) => change(key, 'sending', { sent }),
      onwaiting: (key) => change(key, 'offline'),
      ondone: (key) => change(key, 'arrived', { sent: this.#byKey.get(key)?.bytes ?? 0 }),
      onfailed: (key, refused) =>
        refused === null ? change(key, 'broken') : change(key, 'refused', { note: refused }),
    });
  }

  /** Nothing is on its way: the files are looked at, which takes a moment. */
  #settled(): void {
    this.#hold(false);
    this.#stop?.();
    const id = this.current?.id;
    if (!id) return;
    this.#stop = poll(async () => {
      const set = await api.upload(id);
      if (this.sending || this.current?.id !== id) return false;
      this.current = set;
      if (set.checking) return true;
      const refused = (await api.uploadFiles(id, { status: 'refused', limit: 500 })).items;
      this.#name(refused);
      await this.load();
      if (set.ready && !this.broken.length) this.finished = set;
      return false;
    }, 1000);
  }

  /** Those that the api refused after a look at them. */
  #name(refused: UploadFile[]): void {
    for (const { name, note } of refused) {
      const row = this.rows.find((one) => one.name === name && one.state === 'arrived');
      if (row) Object.assign(row, { state: 'refused', note: note ?? '' });
    }
  }

  /** Those that were given up. */
  goOn(): void {
    for (const row of this.broken) row.state = 'waiting';
    this.#hold(true);
    this.#sender?.retry();
  }

  /** Keeps what has arrived in full. */
  stop(): void {
    const left = this.rows.filter((row) => LIVE.includes(row.state) || row.state === 'broken');
    this.rows = this.rows.filter((row) => !left.includes(row));
    for (const { key } of left) {
      this.#byKey.delete(key);
      this.#sender?.remove(key);
    }
    this.#settled();
  }

  async remove(set: UploadSet, results: boolean): Promise<void> {
    if (set.id === this.current?.id) this.stop();
    await api.deleteUpload(set.id, results);
    if (set.id === this.current?.id) {
      this.#stop?.();
      [this.current, this.rows, this.finished] = [null, [], null];
    }
    await this.load();
  }

  /** The browser asks before the page is closed. */
  #hold(on: boolean): void {
    if (on) addEventListener('beforeunload', ask);
    else removeEventListener('beforeunload', ask);
  }
}

const ask = (event: Event): void => event.preventDefault();

/** For a test: as if the page was opened anew. */
export const newUploading = (): Record<Media, Uploading> => ({
  photo: new Uploading('photo'),
  video: new Uploading('video'),
});
export const uploading = newUploading();
