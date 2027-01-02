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

const KINDS: Record<string, string> = { icon_text: 'Icon and text', qrcode: 'QR code', cut_line_indicator: 'Cut line', html: 'HTML' };
const SHAPES: Record<string, string> = { rect: 'Rectangle', circle: 'Ellipse', line: 'Line' };

/** Name what an element is, as the Add panel does. */
export const itemKind = ({ type, shapeType }: { type: string; shapeType?: unknown }): string =>
  (type === 'shape' && SHAPES[String(shapeType)]) || KINDS[type] || `${type.charAt(0).toUpperCase()}${type.slice(1)}`;
