import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { useStore } from '../store';

const original = useStore.getState();
const names = () => useStore.getState().items.map(item => item.id).join('');
const add = id => useStore.getState().setItems([...useStore.getState().items, { id, type: 'text' }]);
const pause = () => vi.advanceTimersByTime(450);

beforeEach(() => {
  vi.useFakeTimers();
  useStore.getState().hydrateCanvasState({ items: [] }, { resetHistory: true });
});
afterEach(() => { vi.runAllTimers(); vi.useRealTimers(); useStore.setState(original, true); });

test('undo straight after an edit removes only that edit and redo brings it back', () => {
  add('a'); pause(); add('b'); pause(); add('c');
  useStore.getState().undo();
  expect(names()).toBe('ab');
  expect(() => pause()).not.toThrow();
  useStore.getState().redo();
  expect(names()).toBe('abc');
});

test('the very first edit can be undone at once', () => {
  add('a');
  useStore.getState().undo();
  expect(names()).toBe('');
  expect(useStore.getState()).toMatchObject({ canUndo: false, canRedo: true });
});

test('undo after a mere selection is harmless', () => {
  add('a'); pause();
  useStore.getState().selectItem('a');
  useStore.getState().undo();
  expect(names()).toBe('');
  expect(() => pause()).not.toThrow();
  expect(useStore.getState().canRedo).toBe(true);
});

test('changes outside the label neither join edits nor become steps', () => {
  add('a'); vi.advanceTimersByTime(300);
  useStore.getState().selectItem('a'); vi.advanceTimersByTime(150);
  expect(useStore.getState().canUndo).toBe(true);
  const steps = useStore.getState().history.length;
  useStore.getState().selectItem(null); pause();
  expect(useStore.getState().history).toHaveLength(steps);
});

test('a new edit after undo replaces the undone ones and old steps are dropped', () => {
  add('a'); pause(); add('b'); pause();
  useStore.getState().undo(); add('c'); pause();
  expect(names()).toBe('ac'); expect(useStore.getState().canRedo).toBe(false);
  for (let count = 0; count < 60; count += 1) { add('x'); pause(); }
  expect(useStore.getState().history).toHaveLength(50);
});
