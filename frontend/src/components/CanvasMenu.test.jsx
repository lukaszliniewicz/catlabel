import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { useStore } from '../store';
import CanvasMenu from './CanvasMenu';

let root, container, close;
const original = useStore.getState();
const box = id => ({ id, type: 'shape', shapeType: 'rect', x: 0, y: 0, width: 20, height: 20, pageIndex: 0 });
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  container = document.body.appendChild(document.createElement('div')); root = createRoot(container); close = vi.fn();
});
afterEach(async () => { await act(() => root.unmount()); container.remove(); useStore.setState(original, true); });
const open = (...selectedIds) => {
  useStore.setState({ ...original, items: [box('a'), box('b')], currentPage: 0, selectedIds, selectedId: selectedIds.at(-1) ?? null, clipboard: { items: [], dpi: 203 } }, true);
  return act(() => root.render(<CanvasMenu x={10} y={10} onClose={close} />));
};
const entries = () => [...document.querySelectorAll('[role=menuitem]')];
const names = () => entries().map(({ firstChild }) => firstChild.textContent);

test('the menu offers what fits the selection', async () => {
  await open('a');
  expect(names()).toEqual(['Cut', 'Copy', 'Duplicate', 'Forwards', 'Backwards', 'Delete']);
  await act(() => root.render(null)); await open('a', 'b');
  expect(names()).toEqual(['Cut', 'Copy', 'Duplicate', 'Group', 'Delete']);
  await act(() => root.render(null)); await open();
  expect(names()).toEqual(['Select all', 'Clear label', 'Duplicate label']);
});

test('keys move through the menu without touching the label, and an entry runs once', async () => {
  const onWindow = vi.fn(); window.addEventListener('keydown', onWindow);
  await open('a');
  const key = value => act(() => document.activeElement.dispatchEvent(new KeyboardEvent('keydown', { key: value, bubbles: true, cancelable: true })));
  expect(document.activeElement).toBe(entries()[0]);
  await key('ArrowUp'); expect(document.activeElement).toBe(entries().at(-1));
  await key('ArrowDown'); expect(document.activeElement).toBe(entries()[0]);
  await key('Escape'); expect(close).toHaveBeenCalledOnce();
  expect(onWindow).not.toHaveBeenCalled();
  window.removeEventListener('keydown', onWindow);
  await act(() => entries().at(-1).click());
  expect(useStore.getState().items.map(({ id }) => id)).toEqual(['b']);
});

test('a press elsewhere closes the menu', async () => {
  await open('a');
  await act(() => entries()[0].dispatchEvent(new Event('pointerdown', { bubbles: true })));
  expect(close).not.toHaveBeenCalled();
  await act(() => document.body.dispatchEvent(new Event('pointerdown', { bubbles: true })));
  expect(close).toHaveBeenCalledOnce();
});
