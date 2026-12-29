import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { photoBasket } from '#lib/stores/basket.svelte.js';
import PhotosPage from '../routes/photos/+page.svelte';
import { openAt, visits } from './navigation.svelte';
import {
  answer,
  changes,
  page,
  photo,
  PHOTO_ENGINES,
  PHOTO_INFO,
  photoPlan,
  refuse,
} from './server';
import { screenSize } from './setup';

vi.mock('$app/state', () => import('./navigation.svelte'));
vi.mock('$app/navigation', () => import('./navigation.svelte'));

const folder = (items = [photo('a.jpg'), photo('b.jpg')], others = 0) => ({
  ...page([photo('Summer', { is_dir: true, size_bytes: 0 }), ...items]),
  others,
});
const recipe = {
  scale: 2,
  kind: 'photo',
  engine: null,
  settings: { format: 'same', quality: 95, clean: null, location: true },
};
const asked = { ...recipe, on_existing: 'skip', card: null };
/** Waits until it can be pressed: a change of the choice is counted first. */
const press = async (name: string | RegExp) => {
  const button = await screen.findByRole('button', { name });
  await waitFor(() => expect(button).toBeEnabled());
  await userEvent.click(button);
};
const sent = (address: string) => changes.filter(([to]) => to === address).map(([, body]) => body);

beforeEach(() => {
  photoBasket.clear();
  openAt('/photos');
  answer('GET /engines', () => PHOTO_ENGINES);
  answer('GET /media/roots', () => ['movies', 'pictures']);
  answer('GET /photos/browse', () => folder());
  answer('GET /photos/info', () => PHOTO_INFO);
  answer('POST /photos/plan', () => photoPlan());
  answer('POST /photos/jobs', () => ({ ...photoPlan(), batch: { queued: 2 } }));
});

describe('picking photos', () => {
  it('starts in the pictures, takes several, and upscales just those', async () => {
    let root: unknown;
    answer('GET /photos/browse', ({ params }) => {
      root = params.root;
      return folder();
    });
    answer('POST /photos/plan', () => photoPlan({ new: 2 }));
    render(PhotosPage);
    await press('a.jpg');
    expect(root).toBe('pictures');
    expect(screen.getByRole('button', { name: 'a.jpg' })).toHaveAttribute('aria-pressed', 'true');
    await press('b.jpg');
    await press('Upscale 2 photos');
    const photos = ['a.jpg', 'b.jpg'].map((path) => ({ root: 'pictures', path }));
    expect(sent('POST /photos/jobs')).toEqual([{ photos, ...asked }]);
    // The next photos start from nothing.
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'a.jpg' })).toHaveAttribute('aria-pressed', 'false')
    );
  });

  it('takes a whole folder, with what is in it', async () => {
    answer('POST /photos/plan', () => photoPlan({ new: 24, unread: 3 }));
    render(PhotosPage);
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Choose folder Summer' }));
    expect(await screen.findByRole('button', { name: 'Upscale 24 photos' })).toBeVisible();
    expect(screen.getByText(/^3 of them were not opened yet/)).toBeVisible();
    const photos = [{ root: 'pictures', path: 'Summer' }];
    expect(sent('POST /photos/plan')).toEqual([{ photos, ...asked }]);
    answer('GET /photos/browse', () => folder([photo('c.jpg', { path: 'Summer/c.jpg' })]));
    await press('Open folder Summer');
    expect(await screen.findByText(/All photos of this folder are chosen/)).toBeVisible();
    // One of them can still be looked at.
    await press('c.jpg');
    expect(await screen.findByText('4000 x 3000 becomes 8000 x 6000')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Upscale 24 photos' })).toBeVisible();
  });

  it('chooses the folder that is open', async () => {
    render(PhotosPage);
    await press('Choose this whole folder');
    await screen.findByRole('button', { name: 'Upscale 1 photo' });
    expect(sent('POST /photos/plan')).toEqual([
      { photos: [{ root: 'pictures', path: '' }], ...asked },
    ]);
  });

  it('says which setting mounts a folder, when there is none', async () => {
    answer('GET /media/roots', () => []);
    render(PhotosPage);
    await userEvent.click(await screen.findByRole('radio', { name: 'Folder' }));
    expect(await screen.findByText(/MEDIA_PICTURES/)).toBeVisible();
  });

  it('says that a folder has no photos, and what else it has', async () => {
    answer('GET /photos/browse', () => ({ ...page([]), others: 12 }));
    render(PhotosPage);
    expect(await screen.findByText('No photos here')).toBeVisible();
    expect(screen.getByText(/12 files here are not photos/)).toBeVisible();
  });

  it('says why nothing can be shown, and tries again', async () => {
    answer('GET /photos/options', () => refuse(503, 'photos are not there yet'));
    render(PhotosPage);
    expect(await screen.findByRole('alert')).toHaveTextContent('photos are not there yet');
    answer('GET /photos/options', async () => (await import('./server')).PHOTO_OPTIONS);
    await press('Retry');
    expect(await screen.findByRole('button', { name: 'a.jpg' })).toBeVisible();
  });
});

describe('the options of a photo', () => {
  it('shows the size it gets, and sends what was chosen', async () => {
    render(PhotosPage);
    await press('a.jpg');
    expect(await screen.findByText('4000 x 3000 becomes 8000 x 6000')).toBeVisible();
    await userEvent.click(screen.getByRole('radio', { name: '4' }));
    expect(screen.getByText('4000 x 3000 becomes 16000 x 12000')).toBeVisible();
    await userEvent.selectOptions(screen.getByLabelText('What is it?'), 'Drawing');
    await userEvent.selectOptions(screen.getByLabelText('Clean first'), 'noise');
    await userEvent.selectOptions(screen.getByLabelText('File type'), 'png');
    await userEvent.click(screen.getByRole('checkbox', { name: 'Keep where it was taken' }));
    // The plan is asked for shortly after the last change.
    const settings = { format: 'png', quality: 95, clean: 'noise', location: false };
    await waitFor(() =>
      expect(sent('POST /photos/plan').at(-1)).toEqual({
        ...asked,
        photos: [{ root: 'pictures', path: 'a.jpg' }],
        scale: 4,
        kind: 'drawing',
        settings,
      })
    );
    expect(await screen.findByText(/1 min to 2 min/)).toHaveTextContent('8.0 MB to 16.0 MB');
  });

  it('downloads a missing model in place, and goes on', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    try {
      let state: object = { state: 'missing', installed: false };
      const engines = () => PHOTO_ENGINES.map((e) => (e.id === 'lines' ? { ...e, ...state } : e));
      answer('GET /engines', engines);
      answer('POST /engines/lines/download', () => {
        state = { state: 'downloading', installed: false, bytes_done: 15_000_000 };
        return engines()[1];
      });
      render(PhotosPage);
      await user.click(await screen.findByRole('button', { name: 'a.jpg' }));
      await user.selectOptions(screen.getByLabelText('What is it?'), 'Drawing');
      expect(screen.getByRole('button', { name: /^Upscale/ })).toBeDisabled();
      await user.click(screen.getByRole('button', { name: 'Download (30.0 MB)' }));
      expect(await screen.findByText('Downloading, 50%')).toBeVisible();
      state = { state: 'ready', installed: true };
      await vi.advanceTimersByTimeAsync(3000);
      expect(screen.queryByText(/Downloading/)).toBeNull();
      await waitFor(() =>
        expect(screen.getByRole('button', { name: 'Upscale 1 photo' })).toBeEnabled()
      );
    } finally {
      vi.useRealTimers();
    }
  });

  it('lists the photos that are refused with the reason, and takes the others', async () => {
    const refusals = [{ path: 'pictures/b.nef', reason: 'RAW: export it as TIFF or JPEG first' }];
    answer('POST /photos/plan', () => photoPlan({ refused: 1, refusals, finished: 2 }));
    render(PhotosPage);
    await press('a.jpg');
    expect(await screen.findByText('RAW: export it as TIFF or JPEG first')).toBeVisible();
    expect(screen.getByText('pictures/b.nef')).toBeVisible();
    expect(screen.getByText('2 have an upscale already')).toBeVisible();
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Upscale 1 photo' })).toBeEnabled()
    );
  });

  it('says why a photo cannot be opened', async () => {
    answer('GET /photos/info', () => refuse(400, 'the file is damaged'));
    render(PhotosPage);
    await press('a.jpg');
    expect(await screen.findByText(/the file is damaged/)).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Preview' })).toBeNull();
  });

  it('starts with the preset that is the default, and saves another', async () => {
    const mine = {
      ...recipe,
      id: 'p',
      name: 'Scans',
      default: true,
      scale: 4,
      uses: 'webphoto',
      installed: true,
      summary: 'x',
    };
    answer('GET /photos/presets', () => [mine]);
    answer('POST /photos/presets', () => ({
      ...mine,
      id: 'q',
      name: 'Mine',
      scale: 2,
      default: false,
    }));
    render(PhotosPage);
    await press('a.jpg');
    expect(screen.getByRole('radio', { name: '4' })).toBeChecked();
    // Settings that are a preset already are not saved a second time.
    expect(screen.queryByRole('button', { name: 'Save as preset' })).toBeNull();
    await userEvent.click(screen.getByRole('radio', { name: '2' }));
    await press('Save as preset');
    await userEvent.type(screen.getByLabelText('Name'), 'Mine');
    await press('Save');
    expect(sent('POST /photos/presets')).toEqual([{ ...recipe, name: 'Mine', default: false }]);
    expect(await screen.findByRole('option', { name: 'Mine' })).toBeInTheDocument();
  });
});

describe('a preview of a photo', () => {
  it('shows the middle at first, and another part when the frame is moved', async () => {
    answer('POST /photos/previews', () => ({ id: 'p1' }));
    render(PhotosPage);
    await press('a.jpg');
    const frame = await screen.findByRole('button', { name: /^Part to show/ });
    frame.focus();
    await userEvent.keyboard('{ArrowRight}');
    await press('Preview');
    expect(sent('POST /photos/previews')).toEqual([
      {
        root: 'pictures',
        path: 'a.jpg',
        area: { x: 1616, y: 988, w: 1024, h: 1024 },
        settings: [recipe],
      },
    ]);
    expect(visits.map(([to]) => to)).toEqual(['/previews/p1']);
  });

  it('shows less of the photo when one of the settings makes it larger', async () => {
    answer('POST /photos/previews', () => ({ id: 'p1' }));
    render(PhotosPage);
    await press('a.jpg');
    await press('Compare with other settings');
    await userEvent.click(screen.getByRole('radio', { name: '4' }));
    await press('Preview');
    expect(sent('POST /photos/previews')).toMatchObject([
      { area: { w: 512, h: 512 }, settings: [recipe, { ...recipe, scale: 4 }] },
    ]);
  });

  it('gives the same part to a blind round', async () => {
    render(PhotosPage);
    await press('a.jpg');
    await press('Add this part to a blind round');
    expect(photoBasket.clips).toEqual([
      { root: 'pictures', path: 'a.jpg', area: { x: 1488, y: 988, w: 1024, h: 1024 } },
    ]);
  });
});

it('keeps the options in a drawer on a phone', async () => {
  screenSize.width = 390;
  render(PhotosPage);
  await press('a.jpg');
  expect(screen.queryByRole('dialog')).toBeNull();
  const bar = within(screen.getByRole('region', { name: 'Chosen photos' }));
  expect(bar.getByText('1 chosen')).toBeVisible();
  await userEvent.click(bar.getByRole('button', { name: 'Continue' }));
  const drawer = within(screen.getByRole('dialog', { name: 'Upscale photos' }));
  const upscale = await drawer.findByRole('button', { name: 'Upscale 1 photo' });
  await waitFor(() => expect(upscale).toBeEnabled());
  await userEvent.click(upscale);
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
});
