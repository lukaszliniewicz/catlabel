import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { beforeEach, afterEach, expect, test, vi } from 'vitest';
import { useStore } from '../store';
import DocumentRecovery from './DocumentRecovery';
import { serializeCanvasDocument } from '../domain/document';

let root;
let container;
const original = useStore.getState();
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  localStorage.clear();
  useStore.setState(original, true);
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
});
afterEach(async () => {
  await act(() => root.unmount());
  container.remove();
  useStore.setState(original, true);
  vi.useRealTimers();
  vi.restoreAllMocks();
});
const mount = () => act(() => root.render(<DocumentRecovery />));
const click = text => act(() => [...container.querySelectorAll('button')].find(button => button.textContent === text).click());

const DRAFT = 'catlabel_document_draft_v1';
const draftOf = (id, details = {}) => ({ draft_schema: 1, ...details,
  canvas_state: serializeCanvasDocument({ ...original, items: [{ id, type: 'text', text: 'Keep me' }] }) });
/** Store the draft of another visit. Version 0.3 had one key for all of them. */
const store = (id, details, key = DRAFT) => localStorage.setItem(key, JSON.stringify(draftOf(id, details)));
/** List the designs that are stored, by their key. This visit is "own". */
const stored = () => Object.fromEntries(Object.entries({ ...localStorage }).map(([key, raw]) => [
  key.replace(/^catlabel_document_draft_v1:[0-9a-f]{32}$/, 'own').replace(DRAFT, 'old'),
  raw.startsWith('{"') ? JSON.parse(raw).canvas_state.items[0].id : 'unreadable']));
const edit = id => act(() => useStore.getState().setItems([{ id, type: 'text' }]));
const unload = async () => {
  const event = new Event('beforeunload', { cancelable: true });
  await act(() => window.dispatchEvent(event));
  return event;
};

test('recovering opens a new unsaved design that cannot overwrite its project', async () => {
  store('recovered', { project_id: 42, project_revision: 2, updated_at: '2027-01-01T20:31:00Z' });
  await mount();
  expect(container.textContent).toMatch(/Unsaved work from .*2027.* was kept/);
  await click('Recover');
  expect(useStore.getState()).toMatchObject({ currentProjectId: null, currentProjectRevision: null,
    isDocumentDirty: true, items: [{ id: 'recovered', text: 'Keep me' }] });
  expect(container.textContent).toBe('');
  expect(stored()).toEqual({ own: 'recovered' });
  expect(JSON.parse(Object.values({ ...localStorage })[0]).project_id).toBeNull();
});

test.each(['recovered', 'unreadable'])('new edits are kept while %s work is still on offer', async kind => {
  vi.useFakeTimers();
  if (kind === 'recovered') store('recovered'); else localStorage.setItem(DRAFT, '{broken');
  await mount();
  await edit('fresh');
  await act(() => vi.advanceTimersByTime(600));
  expect(stored()).toEqual({ old: kind, own: 'fresh' });
  expect(container.textContent).toContain(kind === 'recovered' ? 'Recovering opens it' : 'cannot be read');
  await click('Discard');
  expect(stored()).toEqual({ own: 'fresh' });
});

test('the newest work is offered first, and what was not answered stays', async () => {
  store('older', { updated_at: '2027-01-01T20:31:00Z' }, `${DRAFT}:a`);
  store('newer', { updated_at: '2027-01-02T20:31:00Z' }, `${DRAFT}:b`);
  await mount();
  expect(container.textContent).toContain('1 more will be offered after this.');
  await click('Discard');
  expect(stored()).toEqual({ 'old:a': 'older' });
  await click('Recover');
  expect(stored()).toEqual({ own: 'older' });
  expect(container.textContent).toBe('');
});

test('each tab keeps its own work, and newer work of another tab is never removed', async () => {
  store('theirs', {}, `${DRAFT}:b`);
  await mount();
  await edit('mine'); await unload();
  expect(stored()).toEqual({ 'old:b': 'theirs', own: 'mine' });
  store('theirs, later', {}, `${DRAFT}:b`);
  await click('Discard');
  expect(stored()).toEqual({ 'old:b': 'theirs, later', own: 'mine' });
  act(() => useStore.getState().hydrateCanvasState({ items: [] }, { resetHistory: true }));
  expect((await unload()).defaultPrevented).toBe(false);
  expect(stored()).toEqual({ 'old:b': 'theirs, later' });
});

test('recovered work that cannot be stored again stays where it was', async () => {
  store('recovered');
  await mount();
  const setItem = Storage.prototype.setItem;
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (key, value) {
    if (key !== DRAFT) throw new Error('Storage full.');
    setItem.call(this, key, value);
  });
  await click('Recover');
  expect(useStore.getState().items[0].id).toBe('recovered');
  expect(container.textContent).toContain('Storage full.');
  expect(stored()).toEqual({ old: 'recovered' });
});

test('a storage failure is shown, keeps the edits and can be dismissed', async () => {
  vi.useFakeTimers();
  await mount();
  const full = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('Storage full.'); });
  await edit('kept');
  await act(() => vi.advanceTimersByTime(600));
  expect(container.querySelector('[role=alert]').textContent).toContain('Storage full.');
  expect((await unload()).defaultPrevented).toBe(true);
  expect(useStore.getState().items[0].id).toBe('kept');
  await click('Dismiss');
  await edit('again'); await act(() => vi.advanceTimersByTime(600));
  expect(container.textContent).toBe('');
  full.mockRestore();
  await edit('fits'); await act(() => vi.advanceTimersByTime(600));
  expect(stored()).toEqual({ own: 'fits' });
});

test('recovering over unsaved edits asks first and never replaces later ones', async () => {
  store('recovered');
  useStore.getState().setItems([{ id: 'kept', type: 'text' }]);
  await mount(); await click('Recover');
  const choose = text => act(() => [...document.querySelectorAll('[role=dialog] button')].find(button => button.textContent === text).click());
  await choose('Keep editing'); expect(useStore.getState().items[0].id).toBe('kept');
  await click('Recover'); await edit('later');
  await choose('Replace and recover'); expect(useStore.getState().items[0].id).toBe('later');
  expect(container.textContent).toContain('your edits were kept');
  await click('Recover'); await choose('Replace and recover');
  expect(useStore.getState()).toMatchObject({ currentProjectId: null, items: [{ id: 'recovered' }], isDocumentDirty: true });
});

test('others can tell whether a copy of the unsaved changes exists', async () => {
  vi.useFakeTimers();
  await mount();
  const write = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('The storage is full.'); });
  await edit('first');
  await act(() => vi.advanceTimersByTime(600));
  expect(useStore.getState().hasDraftFailed).toBe(true);
  write.mockRestore();
  await edit('second');
  await act(() => vi.advanceTimersByTime(600));
  expect(useStore.getState().hasDraftFailed).toBe(false);
  expect(stored()).toEqual({ own: 'second' });
});
