import type { CanvasItem } from './document';
import { newId } from '../utils/newId';

/** Copy an element with everything inside it. Every copy gets an id of its own. */
export const cloneItem = (item: CanvasItem, changes: Partial<CanvasItem> = {}): CanvasItem => {
  const clone = { ...item, ...changes, id: newId() };
  if (!Array.isArray(item.children)) return clone;
  return {
    ...clone,
    children: item.children.map(child => cloneItem(child, { pageIndex: clone.pageIndex })),
  };
};

/** Give every element an id of its own. Older versions repeated ids when copying groups. */
export const withUniqueIds = (items: CanvasItem[], taken = new Set<string>()): CanvasItem[] => items.map(item => {
  const id = !item.id || taken.has(item.id) ? newId() : item.id;
  taken.add(id);
  return { ...item, id, ...(Array.isArray(item.children) ? { children: withUniqueIds(item.children, taken) } : {}) };
});
