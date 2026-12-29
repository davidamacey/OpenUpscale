/** Uploading on both pages, with the network stood in for: what is sent, and what people see of it. */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { UploadSet } from '#lib/api/types.js';
import type { Listener, Sender } from '#lib/upload/sender.js';
import { newUploading, uploading } from '#lib/upload/uploading.svelte.js';
import PhotosPage from '../routes/photos/+page.svelte';
import SettingsPage from '../routes/settings/+page.svelte';
import VideosPage from '../routes/videos/+page.svelte';
import { openAt } from './navigation.svelte';
import {
  answer,
  changes,
  page,
  photo,
  PHOTO_ENGINES,
  PHOTO_INFO,
  photoPlan,
  refuse,
  UPLOAD_LIMITS,
  uploadFile,
  uploadSet,
} from './server';

vi.mock('$app/state', () => import('./navigation.svelte'));
vi.mock('$app/navigation', () => import('./navigation.svelte'));

const network = vi.hoisted(() => ({
  on: null as unknown as Listener,
  sent: [] as { path: string; set: string; url: string | null }[],
  removed: [] as string[],
  retried: 0,
}));
vi.mock('../lib/upload/sender', () => ({
  createSender: (_: unknown, on: Listener): Sender => {
    network.on = on;
    return {
      add: ({ path }, set, url) => {
        network.sent.push({ path, set, url });
        return path;
      },
      retry: () => void (network.retried += 1),
      remove: (key) => network.removed.push(key),
    };
  },
}));

const file = (name: string, text = '12345') =>
  new File([text], name, { type: 'image/jpeg', lastModified: 1000 });
/** The api is asked every second while files are looked at. */
const SLOW = { timeout: 4000 };
const panel = () => screen.findByRole('group', { name: /^Upload / });
const choose = async (...files: File[]) => {
  const input = within(await panel()).getByLabelText(/^Choose (photos|videos)$/);
  await userEvent.upload(input, files, { applyAccept: false });
};
const sent = (address: string) => changes.filter(([to]) => to === address).map(([, body]) => body);

/** What the api knows of the upload. */
let set: UploadSet;
const now = (changed: Partial<UploadSet>) => {
  set = { ...set, ...changed };
};

beforeEach(() => {
  Object.assign(network, { sent: [], removed: [], retried: 0 });
  Object.assign(uploading, newUploading());
  set = uploadSet({ ready: 0 });
  openAt('/photos');
  answer('GET /engines', () => PHOTO_ENGINES);
  answer('GET /media/roots', () => []);
  answer('GET /photos/browse', () => ({ ...page([photo('a.jpg'), photo('b.jpg')]), others: 0 }));
  answer('GET /photos/info', () => PHOTO_INFO);
  answer('POST /photos/plan', () => photoPlan({ new: 2 }));
  answer('POST /uploads', () => set);
  answer('GET /uploads', () => page(network.sent.length ? [set] : []));
  answer('GET /uploads/u1', () => set);
  answer('GET /uploads/u1/files', () => page([]));
});

describe('uploading photos', () => {
  it('opens on Upload when no folder is mounted, and Folder says which setting mounts one', async () => {
    render(PhotosPage);
    expect(await panel()).toBeVisible();
    expect(screen.getByText(/Room for 96.00 GB more/)).toBeVisible();
    expect(screen.getByText(/whoever can open it can use what you upload/)).toBeVisible();
    await userEvent.click(screen.getByRole('radio', { name: 'Folder' }));
    expect(screen.getByText(/MEDIA_PICTURES/)).toBeVisible();
  });

  it('takes no HEIC by name, so that a phone converts nothing', async () => {
    render(PhotosPage);
    const input = within(await panel()).getByLabelText('Choose photos');
    expect(input).toHaveAttribute('accept', 'image/*');
  });

  it('sends the files, shows how far they are, and chooses them when they were looked at', async () => {
    render(PhotosPage);
    await choose(file('a.jpg'), file('b.jpg'));
    await waitFor(() => expect(network.sent).toHaveLength(2));
    expect(sent('POST /uploads')).toEqual([
      { media: 'photo', name: expect.stringMatching(/\d/), files: 2, bytes: 10 },
    ]);
    expect(network.sent[0]).toEqual({ path: 'a.jpg', set: 'u1', url: null });
    network.on.onsent('a.jpg', 5);
    network.on.ondone('a.jpg');
    expect(await screen.findByText(/^1 of 2 files/)).toBeVisible();
    now({ checking: 2 });
    network.on.ondone('b.jpg');
    expect(await screen.findByText('Checking the files')).toBeVisible();
    now({ checking: 0, ready: 2 });
    expect(await screen.findByText('Uploaded', {}, SLOW)).toBeVisible();
    expect(await screen.findByRole('button', { name: 'Upscale 2 photos' }, SLOW)).toBeVisible();
    const photos = [{ root: 'uploads', path: set.path }];
    expect(sent('POST /photos/plan').at(-1)).toMatchObject({ photos });
  });

  it('chooses a single photo itself, so that a part of it can be looked at', async () => {
    const path = `${set.path}/a.jpg`;
    answer('GET /photos/browse', () => ({ ...page([photo('a.jpg', { path })]), others: 0 }));
    render(PhotosPage);
    await choose(file('a.jpg'));
    await waitFor(() => expect(network.sent).toHaveLength(1));
    now({ ready: 1 });
    network.on.ondone('a.jpg');
    expect(await screen.findByText('4000 x 3000 becomes 8000 x 6000')).toBeVisible();
    await waitFor(() =>
      expect(sent('POST /photos/plan').at(-1)).toMatchObject({
        photos: [{ root: 'uploads', path }],
      })
    );
  });

  it('names the files that were refused, and goes on with the others', async () => {
    answer('GET /uploads/u1/files', () =>
      page([uploadFile('c.jpg', { status: 'refused', note: 'it cannot be read' })])
    );
    render(PhotosPage);
    await choose(file('a.jpg'), file('b.gif'), file('c.jpg'));
    await waitFor(() => expect(network.sent).toHaveLength(3));
    network.on.onfailed('b.gif', 'GIF is not taken');
    now({ ready: 1, refused: 1 });
    for (const name of ['a.jpg', 'c.jpg']) network.on.ondone(name);
    expect(await screen.findByText('2 files were not taken:')).toBeVisible();
    const refused = screen.getAllByRole('listitem').map((item) => item.textContent);
    expect(refused).toEqual(expect.arrayContaining(['b.gif: GIF is not taken']));
    expect(refused).toEqual(expect.arrayContaining(['c.jpg: it cannot be read']));
    expect(await screen.findByText(/^1 of 1 file,/)).toBeVisible();
  });

  it('waits for the connection and goes on by itself', async () => {
    render(PhotosPage);
    await choose(file('a.jpg'));
    await waitFor(() => expect(network.sent).toHaveLength(1));
    network.on.onwaiting('a.jpg');
    expect(await screen.findByText('Waiting for the connection')).toBeVisible();
    network.on.onsent('a.jpg', 3);
    expect(await screen.findByText('Uploading')).toBeVisible();
  });

  it('can go on by hand after it was given up, or be cancelled', async () => {
    render(PhotosPage);
    await choose(file('a.jpg'), file('b.jpg'));
    await waitFor(() => expect(network.sent).toHaveLength(2));
    network.on.ondone('b.jpg');
    network.on.onfailed('a.jpg', null);
    await userEvent.click(await screen.findByRole('button', { name: 'Go on' }));
    expect(network.retried).toBe(1);
    expect(await screen.findByText('Uploading')).toBeVisible();
    await userEvent.click(screen.getByRole('button', { name: 'Cancel the rest' }));
    expect(network.removed).toEqual(['a.jpg']);
    expect(await screen.findByText(/^1 of 1 file,/)).toBeVisible();
  });

  it('sends only the rest when the same files are chosen after a reload', async () => {
    set = uploadSet({ receiving: 1, ready: 1 });
    answer('GET /uploads', () => page([set]));
    answer('GET /uploads/u1/files', () =>
      page([uploadFile('a.jpg', { received: 3 }), uploadFile('b.jpg', { status: 'ready' })])
    );
    render(PhotosPage);
    expect(await screen.findByText(/did not arrive in full/)).toBeVisible();
    await choose(file('a.jpg'), file('b.jpg'), file('new.jpg'));
    await waitFor(() => expect(network.sent).toHaveLength(2));
    expect(network.sent).toEqual([
      { path: 'a.jpg', set: 'u1', url: '/api/uploads/files/a.jpg' },
      { path: 'new.jpg', set: 'u1', url: null },
    ]);
    expect(sent('POST /uploads')).toEqual([]);
  });

  it('says why nothing fits, and why nothing can be uploaded', async () => {
    answer('POST /uploads', () => refuse(413, 'there is room for 1.0 GB and not for 2.0 GB'));
    const { unmount } = render(PhotosPage);
    await choose(file('a.jpg'));
    expect(await screen.findByRole('alert')).toHaveTextContent('there is room for 1.0 GB');
    unmount();
    const reason = 'uploads are turned off: set UPLOADS=on';
    answer('GET /uploads/limits', () => ({ ...UPLOAD_LIMITS, enabled: false, reason }));
    render(PhotosPage);
    expect(await screen.findByText(/Uploads are turned off.*under Folder/)).toBeVisible();
    await waitFor(() => expect(screen.queryByRole('group', { name: /^Upload / })).toBeNull());
  });

  it('takes files that are dropped on it', async () => {
    render(PhotosPage);
    const dropped = file('a.jpg');
    const items = [{ webkitGetAsEntry: () => null, getAsFile: () => dropped }];
    await fireEvent.drop(await panel(), { dataTransfer: { items, files: [dropped] } });
    await waitFor(() => expect(network.sent).toHaveLength(1));
  });
});

describe('the uploads that are there', () => {
  beforeEach(() => {
    set = uploadSet();
    answer('GET /uploads', () => page([set]));
  });

  it('opens one, and deletes it with its results only when asked to', async () => {
    let asked: unknown;
    answer('DELETE /uploads/u1', ({ params }) => {
      asked = params;
      answer('GET /uploads', () => page([]));
    });
    render(PhotosPage);
    await userEvent.click(await screen.findByRole('button', { name: 'Open Summer' }));
    expect(await screen.findByRole('button', { name: 'a.jpg' })).toBeVisible();
    await userEvent.click(screen.getByRole('button', { name: 'Delete Summer' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(within(dialog).getByRole('checkbox', { name: /finished files/ }));
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete' }));
    await waitFor(() => expect(asked).toEqual({ results: true }));
    await waitFor(() => expect(screen.queryByRole('button', { name: 'a.jpg' })).toBeNull());
  });

  it('says why one cannot be deleted', async () => {
    answer('DELETE /uploads/u1', () => refuse(409, 'a job still needs it'));
    render(SettingsPage);
    await userEvent.click(await screen.findByRole('button', { name: 'Delete Summer' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('a job still needs it');
  });

  it('shows in the settings what there is and what bounds it', async () => {
    render(SettingsPage);
    const uploads = await screen.findByRole('region', { name: 'Uploads' });
    expect(await within(uploads).findByText(/4.00 GB of 100.00 GB are used/)).toBeVisible();
    expect(within(uploads).getByText('Summer')).toBeVisible();
  });
});

it('opens the one video of an upload with its options', async () => {
  const path = `${set.path}/old.avi`;
  openAt('/videos');
  const { ENGINES } = await import('./server');
  answer('GET /engines', () => ENGINES);
  answer('GET /media/index', () => ({ status: 'done' }));
  answer('GET /media/browse', () => page([photo('old.avi', { path })]));
  answer('GET /media/info', () => ({
    width: 640,
    height: 480,
    sample_aspect_ratio: '1:1',
    duration_s: 30,
    video_codec: 'mpeg4',
    frame_rate: '25/1',
    audio_codecs: [],
  }));
  render(VideosPage);
  await choose(file('old.avi'));
  await waitFor(() => expect(network.sent).toHaveLength(1));
  expect(sent('POST /uploads')).toEqual([{ media: 'video', name: 'old.avi', files: 1, bytes: 5 }]);
  now({ ready: 1 });
  network.on.ondone('old.avi');
  const steps = await screen.findByRole('complementary', { name: 'old.avi' });
  expect(await within(steps).findByRole('button', { name: 'Queue' })).toBeVisible();
});
