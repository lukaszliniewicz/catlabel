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
const RECOVERY = 'catlabel_document_recovery_v1';
const draftOf = (id, details = {}) => ({ draft_schema: 1, ...details,
  canvas_state: serializeCanvasDocument({ ...original, items: [{ id, type: 'text', text: 'Keep me' }] }) });
const store = (id, details) => localStorage.setItem(DRAFT, JSON.stringify(draftOf(id, details)));
const stored = () => JSON.parse(localStorage.getItem(DRAFT))?.canvas_state.items[0].id;
const waiting = () => JSON.parse(localStorage.getItem(RECOVERY))?.map(draft => draft.canvas_state?.items[0].id ?? 'unreadable');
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
  expect(JSON.parse(localStorage.getItem(DRAFT)).project_id).toBeNull();
  expect(localStorage.getItem(RECOVERY)).toBeNull();
});

test.each(['recovered', 'unreadable'])('new edits are kept while %s work is still on offer', async kind => {
  vi.useFakeTimers();
  if (kind === 'recovered') store('recovered'); else localStorage.setItem(DRAFT, '{broken');
  await mount();
  await edit('fresh');
  await act(() => vi.advanceTimersByTime(600));
  expect(stored()).toBe('fresh');
  expect(waiting()).toEqual([kind]);
  expect(container.textContent).toContain(kind === 'recovered' ? 'Recovering opens it' : 'cannot be read');
  await click('Discard');
  expect(localStorage.getItem(RECOVERY)).toBeNull();
  expect(stored()).toBe('fresh');
});

test('work that was neither recovered nor discarded is offered again, after anything newer', async () => {
  localStorage.setItem(RECOVERY, JSON.stringify([draftOf('older', { updated_at: '2027-01-01T20:31:00Z' })]));
  store('newer', { updated_at: '2027-01-02T20:31:00Z' });
  await mount();
  expect(waiting()).toEqual(['newer', 'older']);
  expect(container.textContent).toContain('1 more will be offered after this.');
  await click('Discard');
  expect(waiting()).toEqual(['older']);
  await click('Recover');
  expect(useStore.getState().items[0].id).toBe('older');
  expect(localStorage.getItem(RECOVERY)).toBeNull();
  expect(container.textContent).toBe('');
});

test('a tab without edits leaves the work of another tab alone', async () => {
  await mount();
  store('other-tab');
  expect((await unload()).defaultPrevented).toBe(false);
  expect(stored()).toBe('other-tab');
  await edit('mine'); await unload();
  expect(stored()).toBe('mine');
  store('other-tab');
  act(() => useStore.getState().hydrateCanvasState({ items: [] }, { resetHistory: true })); await unload();
  expect(stored()).toBe('other-tab');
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
  expect(stored()).toBe('fits');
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
