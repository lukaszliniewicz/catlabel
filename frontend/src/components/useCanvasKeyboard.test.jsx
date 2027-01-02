import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { beforeEach, afterEach, expect, test } from 'vitest';
import useCanvasKeyboard from './useCanvasKeyboard';
import { useStore } from '../store';
let root, container;
const original = useStore.getState();
const Harness = () => <><output>{useCanvasKeyboard() ? 'Panning' : 'Idle'}</output><input aria-label="Text" /><button>Object selection</button></>;
beforeEach(() => { globalThis.IS_REACT_ACT_ENVIRONMENT = true; container = document.createElement('div'); document.body.append(container); root = createRoot(container); useStore.setState({ ...original, items: [{ id: 'selected', type: 'text', x: 5, y: 10, text: 'Keep' }], selectedId: 'selected', selectedIds: ['selected'] }, true); });
afterEach(async () => { await act(() => root.unmount()); container.remove(); useStore.setState(original, true); });
const key = async (target, value, options = {}) => act(() => target.dispatchEvent(new KeyboardEvent('keydown', { key: value, code: value === ' ' ? 'Space' : '', bubbles: true, cancelable: true, ...options })));
test('canvas arrows move selected objects while editable and button targets keep their own keyboard behavior', async () => {
  await act(() => root.render(<Harness />));
  await key(window, 'ArrowRight'); expect(useStore.getState().items[0].x).toBe(6);
  await key(window, 'ArrowDown', { shiftKey: true }); expect(useStore.getState().items[0].y).toBe(20);
  await key(container.querySelector('input'), 'Delete');
  await key(container.querySelector('button'), 'ArrowRight');
  expect(useStore.getState().items[0]).toMatchObject({ x: 6, y: 20 });
});
test('pan mode ends when the window loses focus and does not start from form controls', async () => {
  await act(() => root.render(<Harness />));
  await key(window, ' '); expect(container.querySelector('output').textContent).toBe('Panning');
  await act(() => window.dispatchEvent(new Event('blur'))); expect(container.querySelector('output').textContent).toBe('Idle');
  await key(container.querySelector('input'), ' '); expect(container.querySelector('output').textContent).toBe('Idle');
  await key(window, ' '); await act(() => window.dispatchEvent(new KeyboardEvent('keyup', { code: 'Space' })));
  expect(container.querySelector('output').textContent).toBe('Idle');
});

test('shortcuts copy, paste, duplicate and select, also in Cyrillic', async () => {
  await act(() => root.render(<Harness />));
  const ctrl = { ctrlKey: true };
  const items = () => useStore.getState().items;
  await key(window, 'c', ctrl); await key(window, 'v', ctrl);
  expect(items()).toMatchObject([{ x: 5, y: 10 }, { x: 21, y: 26, text: 'Keep' }]);
  expect(useStore.getState().selectedIds).toEqual([items()[1].id]);
  await key(window, 'м', { ...ctrl, code: 'KeyV' });
  expect(items()[2]).toMatchObject({ x: 37, y: 42 });
  await key(window, 'a', ctrl); expect(useStore.getState().selectedIds).toHaveLength(3);
  await key(window, 'd', ctrl); expect(items()).toHaveLength(6);
  await key(window, 'x', ctrl); expect(items()).toHaveLength(3);
  await key(window, 'a', ctrl); await key(window, 'Escape');
  expect(useStore.getState().selectedIds).toEqual([]);
  expect(new Set(items().map(({ id }) => id)).size).toBe(3);
});
test('copies go to the page in view and keep their size on another resolution', async () => {
  await act(() => root.render(<Harness />));
  useStore.setState({ currentDpi: 203 });
  await key(window, 'c', { ctrlKey: true });
  useStore.setState({ currentDpi: 406, currentPage: 2, selectedIds: [], selectedId: null });
  await key(window, 'v', { ctrlKey: true });
  expect(useStore.getState().items[1]).toMatchObject({ x: 10, y: 20, pageIndex: 2 });
});
test('the browser keeps its own shortcuts', async () => {
  await act(() => root.render(<Harness />));
  const event = new KeyboardEvent('keydown', { key: 'p', ctrlKey: true, bubbles: true, cancelable: true });
  await act(() => window.dispatchEvent(event));
  expect(event.defaultPrevented).toBe(false);
  useStore.setState({ selectedIds: [], selectedId: null });
  const copy = new KeyboardEvent('keydown', { key: 'c', ctrlKey: true, bubbles: true, cancelable: true });
  await act(() => window.dispatchEvent(copy));
  expect(copy.defaultPrevented).toBe(false);
});
