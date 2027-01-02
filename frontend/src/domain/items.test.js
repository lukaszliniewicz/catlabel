import { afterEach, beforeEach, expect, test } from 'vitest';
import { useStore } from '../store';
import { scaleItemForDpi } from './document';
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
  const scaled = scaleItemForDpi({ type: 'text', size: 30, height: 40 }, 2);
  expect(scaled).toMatchObject({ size: 60, height: 80, width: 200 });
  expect(scaleItemForDpi({ type: 'barcode', width: '50%' }, 2)).toMatchObject({ width: '50%', height: 100 });
  expect(scaleItemForDpi({ type: 'text', size: 30 }, 1)).toEqual({ type: 'text', size: 30 });
});
