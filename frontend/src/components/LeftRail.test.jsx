import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { beforeEach, afterEach, expect, test, vi } from 'vitest';
import LeftRail from './LeftRail';
import { useStore } from '../store';
import * as apiClient from '../utils/apiClient';

let root, container, readers, images;
const original = useStore.getState();
const png = 'data:image/png;base64,iVBORw0KGgo=';
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  readers = []; images = [];
  vi.useFakeTimers();
  vi.stubGlobal('FileReader', class {
    readyState = 0;
    readAsDataURL() { this.readyState = 1; readers.push(this); }
    abort() { this.readyState = 2; this.aborted = true; this.onabort?.(); }
    complete() { this.readyState = 2; this.result = png; this.onload?.(); }
  });
  vi.stubGlobal('Image', class {
    naturalWidth = 200;
    naturalHeight = 100;
    set src(value) { this.source = value; if (value) images.push(this); }
    get src() { return this.source; }
  });
  useStore.setState({ ...original, items: [], selectedId: null, selectedIds: [], canvasWidth: 100, canvasHeight: 60, currentDpi: 300, currentPage: 2, isNarrowLayout: false, leftPanel: 'add' }, true);
  container = document.createElement('div'); document.body.append(container); root = createRoot(container);
});
afterEach(async () => {
  await act(() => root.unmount()); container.remove();
  vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.useRealTimers();
  useStore.setState(original, true);
});
const mount = () => act(() => root.render(<LeftRail />));
const choose = async (kind, file = new File(['fixture'], kind === 'pdf' ? 'fixture.pdf' : 'fixture.png')) => {
  const input = container.querySelector(`input[accept="${kind === 'pdf' ? 'application/pdf' : 'image/*'}"]`);
  Object.defineProperty(input, 'files', { value: [file], configurable: true });
  await act(() => input.dispatchEvent(new Event('change', { bubbles: true })));
};
const load = async index => act(() => images[index].onload?.());

test('each page of a PDF gets a label of its own, together and once all could be read', async () => {
  const json = vi.spyOn(apiClient, 'apiJson').mockResolvedValue({ images: [png, png] });
  await mount(); const revision = useStore.getState().documentRevision;
  await choose('pdf');
  expect(container.querySelector('button[aria-label="Image"]').disabled).toBe(true);
  expect(useStore.getState().items).toEqual([]);
  await load(0); expect(useStore.getState().items).toEqual([]);
  await load(1);
  expect(useStore.getState().items).toMatchObject([
    { name: 'fixture.pdf, page 1', pageIndex: 2, x: 0, y: 5, width: 100, height: 50 },
    { name: 'fixture.pdf, page 2', pageIndex: 3, x: 0, y: 5, width: 100, height: 50 }
  ]);
  expect(useStore.getState().pageLayouts.map(layout => layout.pageIndex)).toContain(3);
  expect(useStore.getState().currentPage).toBe(2);
  expect(useStore.getState().documentRevision).toBe(revision + 1);
  expect(new Set(useStore.getState().items.map(item => item.id)).size).toBe(2);
  expect(images.every(image => image.src === '')).toBe(true);
  expect(container.textContent).toContain('2 pages added, each on a label of its own, and reduced to fit.');
  expect(json.mock.calls[0][0]).toBe('/api/pdf/convert?dpi=300');
  expect(json.mock.calls[0][2].timeoutMs).toBe(120_000);
  const validate = json.mock.calls[0][2].validate;
  expect(validate({ images: [png] })).toBe(true);
  expect(validate({ images: [] })).toBe(false);
  expect(validate({ images: ['https://example.com/image.png'] })).toBe(false);
});

test('a later PDF decode failure leaves the canvas untouched and releases images', async () => {
  vi.spyOn(apiClient, 'apiJson').mockResolvedValue({ images: [png, png] });
  await mount(); await choose('pdf'); await load(0);
  await act(() => images[1].onerror());
  expect(useStore.getState().items).toEqual([]);
  expect(container.querySelector('[role="alert"]').textContent).toContain('could not be decoded');
  expect(images.every(image => image.src === '')).toBe(true);
});

test('a different document cancels pending conversion and rejects a noncooperative late response', async () => {
  let resolve;
  const json = vi.spyOn(apiClient, 'apiJson').mockImplementation(() => new Promise(done => { resolve = done; }));
  await mount(); await choose('pdf');
  await act(() => useStore.getState().hydrateCanvasState({ document_version: 1, dpi: 203, width: 250, height: 125, items: [] }, { resetHistory: true }));
  expect(json.mock.calls[0][1].signal.aborted).toBe(true);
  await act(() => resolve({ images: [png] }));
  expect(useStore.getState().items).toEqual([]); expect(images).toEqual([]);
  expect(container.querySelector('[role="alert"]').textContent).toContain('Another design was opened');
});

test('work on the design goes on during an import, and the picture goes to the label where it began', async () => {
  useStore.setState({ canvasWidth: 400, canvasHeight: 300, pageLayouts: [0, 1, 2].map(pageIndex => ({ pageIndex })) });
  await mount(); await choose('image'); await act(() => readers[0].complete());
  await act(() => { useStore.getState().addItem({ id: 'kept', type: 'text', text: 'Keep this' }); useStore.getState().setCurrentPage(0); });
  await load(0);
  expect(useStore.getState().items).toMatchObject([{ id: 'kept' }, { name: 'fixture.png', pageIndex: 2, x: 100, y: 100, width: 200, height: 100 }]);
  expect(useStore.getState().currentPage).toBe(2);
  expect(container.querySelector('[role=status]').textContent).toBe('fixture.png added.');
});

test('a picture goes to the label in view if its own was deleted meanwhile', async () => {
  useStore.setState({ pageLayouts: [0, 1, 2].map(pageIndex => ({ pageIndex })) });
  await mount(); await choose('image'); await act(() => readers[0].complete());
  await act(() => useStore.getState().deletePage(2)); await load(0);
  expect(useStore.getState().items).toMatchObject([{ pageIndex: 1 }]);
});

test('a picture stays with its label when one before it was deleted', async () => {
  useStore.setState({ currentPage: 1, pageLayouts: [0, 1, 2].map(pageIndex => ({ pageIndex })) });
  await mount(); await choose('image'); await act(() => readers[0].complete());
  await act(() => useStore.getState().deletePage(0)); await load(0);
  expect(useStore.getState().items).toMatchObject([{ pageIndex: 0 }]);
});

test('PDF pages keep their real size if the resolution changes during the import', async () => {
  vi.spyOn(apiClient, 'apiJson').mockResolvedValue({ images: [png] });
  useStore.setState({ currentDpi: 200, canvasWidth: 900, canvasHeight: 900 });
  await mount(); await choose('pdf');
  await act(() => useStore.setState({ currentDpi: 300 })); await load(0);
  expect(useStore.getState().items).toMatchObject([{ width: 300, height: 150 }]);
});

test('an import that is too large for the design says so and allows another one', async () => {
  useStore.setState({ currentPage: 0, pageLayouts: Array.from({ length: 499 }, (_, pageIndex) => ({ pageIndex })) });
  vi.spyOn(apiClient, 'apiJson').mockResolvedValue({ images: [png, png, png] });
  await mount(); await choose('pdf'); await load(0); await load(1); await load(2);
  expect(container.querySelector('[role="alert"]').textContent).toContain('up to 500 labels');
  expect(container.querySelector('button[aria-label="Image"]').disabled).toBe(false);
  expect(useStore.getState().items).toEqual([]);
});

test('new labels never get a number that cannot be saved', () => {
  useStore.setState({ currentPage: 0, pageLayouts: [0, 499].map(pageIndex => ({ pageIndex })) });
  useStore.getState().addPictures([1, 2, 3].map(() => ({ src: png, width: 10, height: 10 })), 499);
  expect(useStore.getState().items.map(item => item.pageIndex)).toEqual([499, 1, 2]);
});

test('a page that is one dot larger than the label is not scaled', () => {
  useStore.setState({ canvasWidth: 812, canvasHeight: 1218 });
  expect(useStore.getState().addPictures([{ src: png, width: 813, height: 1219 }], 2)).toBe(false);
  expect(useStore.getState().items).toMatchObject([{ width: 813, height: 1219 }]);
});

test('explicit cancellation aborts reading, releases busy state and permits another import', async () => {
  await mount(); await choose('image');
  await act(() => [...container.querySelectorAll('button')].find(button => button.textContent === 'Cancel import').click());
  expect(readers[0].aborted).toBe(true);
  expect(container.querySelector('[role="alert"]').textContent).toContain('cancelled');
  await choose('image'); await act(() => readers[1].complete()); await load(0);
  expect(useStore.getState().items).toHaveLength(1);
});

test('an image that never loads times out without partial changes', async () => {
  await mount(); await choose('image'); await act(() => readers[0].complete());
  await act(async () => vi.advanceTimersByTimeAsync(8_000));
  expect(useStore.getState().items).toEqual([]);
  expect(images[0].src).toBe('');
  expect(container.querySelector('[role="alert"]').textContent).toContain('timed out');
});

test('unmount aborts the owned reader and a late callback cannot modify the document', async () => {
  await mount(); await choose('image'); const late = readers[0].onload;
  await act(() => root.render(null));
  expect(readers[0].aborted).toBe(true);
  readers[0].result = png; await act(() => late());
  expect(useStore.getState().items).toEqual([]); expect(images).toEqual([]);
});

test('oversized image files are rejected before reading', async () => {
  const file = new File(['fixture'], 'large.png'); Object.defineProperty(file, 'size', { value: 8 * 1024 * 1024 + 1 });
  await mount(); await choose('image', file);
  expect(readers).toEqual([]);
  expect(container.querySelector('[role="alert"]').textContent).toContain('8 MiB');
});

test('an import goes on under another panel, and its message disappears by itself', async () => {
  await mount(); await choose('image');
  await act(() => container.querySelector('#rail-data').click());
  expect(container.querySelector('section').getAttribute('aria-label')).toBe('Data');
  expect(container.textContent).toContain('Reading image…');
  await act(() => readers[0].complete()); await load(0);
  expect(container.textContent).toContain('fixture.png added');
  await act(async () => vi.advanceTimersByTimeAsync(8_000));
  expect(container.textContent).not.toContain('fixture.png added');
  expect(useStore.getState().items).toHaveLength(1);
});

test('one panel is open at a time, and in a narrow window it makes room for what was added', async () => {
  await mount();
  const isOpen = () => [...container.querySelectorAll('nav button')].filter(button => button.getAttribute('aria-expanded') === 'true').map(button => button.textContent);
  expect(isOpen()).toEqual(['Add']);
  await act(() => container.querySelector('#rail-projects').click());
  expect(isOpen()).toEqual(['Projects']);
  await act(() => container.querySelector('#rail-projects').click());
  expect(isOpen()).toEqual([]);

  await act(() => useStore.getState().setLayoutViewport(true));
  await act(() => container.querySelector('#rail-add').click());
  await act(() => [...container.querySelectorAll('button')].find(button => button.textContent === 'Rectangle').click());
  expect(useStore.getState().items).toMatchObject([{ type: 'shape', shapeType: 'rect' }]);
  expect(isOpen()).toEqual([]);

  await act(() => container.querySelector('#rail-data').click());
  await act(() => container.querySelector('section button').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })));
  expect(isOpen()).toEqual([]);
  expect(document.activeElement.id).toBe('rail-data');
});
