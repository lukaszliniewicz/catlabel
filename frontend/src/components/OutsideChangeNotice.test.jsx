import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { beforeEach, afterEach, expect, test, vi } from 'vitest';
import { useStore } from '../store';
import OutsideChangeNotice from './OutsideChangeNotice';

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
const mount = () => act(() => root.render(<OutsideChangeNotice />));
const click = text => act(() => [...container.querySelectorAll('button')].find(button => button.textContent === text).click());

test('external revision notice preserves dirty canvas and undo history', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ id: 42, revision: 3 }), { status: 200, headers: { 'Content-Type': 'application/json' } })));
  useStore.setState({ currentProjectId: 42, currentProjectRevision: 2 });
  useStore.getState().setItems([{ id: 'local-edit', type: 'text', text: 'Keep this' }]);
  const before = useStore.getState();
  await mount();
  expect(container.textContent).toContain('This design was saved somewhere else');
  expect(useStore.getState().items).toBe(before.items);
  expect(useStore.getState().history).toBe(before.history);
  expect(useStore.getState().currentProjectRevision).toBe(2);
  expect(useStore.getState().isDocumentDirty).toBe(true);
  await click('Not now');
  expect(container.textContent).toBe('');
  vi.unstubAllGlobals();
});

test('a dismissed version of one project does not hide the same number of another', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ revision: 3 }), { status: 200, headers: { 'Content-Type': 'application/json' } })));
  useStore.setState({ currentProjectId: 42, currentProjectRevision: 2 });
  await mount(); await click('Not now');
  expect(container.textContent).toBe('');
  await act(async () => useStore.setState({ currentProjectId: 43 }));
  expect(container.textContent).toContain('This design was saved somewhere else');
  vi.unstubAllGlobals();
});
