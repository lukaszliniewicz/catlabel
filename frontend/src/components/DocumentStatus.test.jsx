import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { beforeEach, afterEach, expect, test, vi } from 'vitest';
import { useStore } from '../store';
import DocumentStatus from './DocumentStatus';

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
const mount = () => act(() => root.render(<DocumentStatus open onClose={() => {}} />));
const click = text => act(() => [...container.querySelectorAll('button')].find(button => button.textContent === text).click());

test('print receipts remain visible with physical completion explicitly unverified', async () => {
  useStore.setState({ lastPrintReceipt: { status: 'submitted', submitted: 2, physical_completion: 'unverified' } });
  await mount(); expect(container.textContent).toContain('2 labels submitted'); expect(container.textContent).toContain('completion is unverified');
  await act(() => useStore.setState({ isPrinting: true })); expect(container.textContent).toContain('Submitting labels');
});

test('Status cancels preparation through the guarded job callback before physical submission', async () => {
  const pending = { id: 88 };
  useStore.setState({ pendingPrintJob: pending, isPreparingForPrint: true,
    printPreparationProgress: { completed: 1, total: 5 } });
  await mount();
  expect(container.querySelector('progress').value).toBe(1);
  await click('Cancel preparation');
  expect(useStore.getState()).toMatchObject({ pendingPrintJob: null, isPreparingForPrint: false,
    isPrinting: false, printPreparationProgress: null });
  expect(useStore.getState().apiError).toContain('cancelled before submission');
});

test('external revision notice preserves dirty canvas and undo history', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ id: 42, revision: 3 }), { status: 200, headers: { 'Content-Type': 'application/json' } })));
  useStore.setState({ currentProjectId: 42, currentProjectRevision: 2 });
  useStore.getState().setItems([{ id: 'local-edit', type: 'text', text: 'Keep this' }]);
  const before = useStore.getState();
  await mount();
  expect(container.textContent).toContain('changed outside the editor');
  expect(useStore.getState().items).toBe(before.items);
  expect(useStore.getState().history).toBe(before.history);
  expect(useStore.getState().currentProjectRevision).toBe(2);
  expect(useStore.getState().isDocumentDirty).toBe(true);
  vi.unstubAllGlobals();
});
