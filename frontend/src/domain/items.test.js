import { afterEach, beforeEach, expect, test } from 'vitest';
import { useStore } from '../store';
import { scaleItem } from './geometry';
import { withUniqueIds } from './items';

const original = useStore.getState();
const group = { id: 'group', type: 'group', x: 0, y: 0, width: 10, height: 10, pageIndex: 0, children: [
  { id: 'text', type: 'text', text: 'Tea', pageIndex: 0 },
  { id: 'inner', type: 'group', pageIndex: 0, children: [{ id: 'code', type: 'qrcode', pageIndex: 0 }] }
] };
const everyItem = items => items.flatMap(item => [item, ...everyItem(item.children || [])]);

beforeEach(() => useStore.getState().hydrateCanvasState({ items: [group] }, { resetHistory: true }));
afterEach(() => useStore.setState(original, true));

test.each([
  ['duplicatePage', state => state.duplicatePage(0), 2],
  ['duplicateItem', state => state.duplicateItem('group', 2, 1), 3],
  ['multiplyWorkspace', state => state.multiplyWorkspace(3), 4],
])('%s gives every copied element an id of its own', (_name, copy, copies) => {
  copy(useStore.getState());
  const { items } = useStore.getState();
  const all = everyItem(items);
  expect(items).toHaveLength(copies);
  expect(new Set(all.map(item => item.id)).size).toBe(4 * copies);
  for (const item of items) expect(everyItem([item]).every(part => part.pageIndex === item.pageIndex)).toBe(true);
  expect(items.at(-1).children[0].text).toBe('Tea');
});

test('a design saved with repeated ids opens with unique ones', () => {
  const copy = { ...group, id: 'copy' };
  const all = everyItem(withUniqueIds([group, copy]));
  expect(new Set(all.map(item => item.id)).size).toBe(8);
  expect(all.slice(0, 4).map(item => item.id)).toEqual(['group', 'text', 'inner', 'code']);
});

test('an element without a size keeps its printed size at another resolution', () => {
  const scaled = scaleItem({ type: 'text', size: 30, height: 40 }, 2);
  expect(scaled).toMatchObject({ size: 60, height: 80, width: 200 });
  expect(scaleItem({ type: 'barcode', width: '50%' }, 2)).toMatchObject({ width: '50%', height: 100 });
  expect(scaleItem({ type: 'shape', shapeType: 'rect', width: 40 }, 2)).toMatchObject({ width: 80, height: 100 });
  expect(scaleItem({ type: 'shape', shapeType: 'line', width: 40 }, 2)).toMatchObject({ width: 80, height: 2 });
  expect(scaleItem({ type: 'qrcode', width: 40 }, 2)).toEqual({ type: 'qrcode', width: 80 });
  expect(scaleItem({ type: 'text' }, 2)).toMatchObject({ size: 24 });
  expect(scaleItem({ type: 'text', size: 30 }, 1)).toEqual({ type: 'text', size: 30 });
});

test('an element without a position can be moved like any other', () => {
  useStore.getState().hydrateCanvasState({ items: [{ id: 'lost', type: 'text', y: 4, children: null }] }, { resetHistory: true });
  expect(useStore.getState().items[0]).toMatchObject({ x: 0, y: 4 });
});

test('a mistyped number of copies cannot freeze the editor', () => {
  useStore.getState().multiplyWorkspace(1e6);
  expect(useStore.getState().items).toHaveLength(101);
  useStore.getState().duplicateItem('group', 1e6, 1);
  expect(useStore.getState().items).toHaveLength(201);
});
