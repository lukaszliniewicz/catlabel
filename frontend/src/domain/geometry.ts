import type { CanvasItem } from './document';

/** The empty space around a label, where elements can be parked or selected from. */
export const WORKSPACE_PAD = 40;

export interface Box { x: number; y: number; width: number; height: number }

const finite = (value: unknown, fallback: number): number => {
  const number = typeof value === 'number' || typeof value === 'string' ? Number(value) : NaN;
  return Number.isFinite(number) ? number : fallback;
};

/** Turn sizes in percent of the label, which agents and imports may give, into printer dots. Give each element a position. */
export const withDots = (item: CanvasItem, width: number, height: number): CanvasItem => {
  const next: CanvasItem = { ...item };
  for (const [key, span] of [['x', width], ['width', width], ['y', height], ['height', height]] as const) {
    const value = item[key];
    if (value == null && (key === 'x' || key === 'y')) next[key] = 0;
    else if (typeof value === 'string') next[key] = value.trim().endsWith('%') ? finite(value.trim().slice(0, -1), 0) * span / 100 : finite(value, 0);
  }
  if (Array.isArray(item.children)) next.children = item.children.map(child => withDots(child, width, height));
  return next;
};

export const isLine = (item: CanvasItem): boolean => item.type === 'shape' && item.shapeType === 'line';

/** The box that an element is drawn in, seen from its own position and before it is turned. */
export const localBox = (item: CanvasItem, text: string | null | undefined = item.text): Box => {
  const width = finite(item.width, 0) || 100;
  const height = finite(item.height, 0);
  // A line is drawn around its position, and its height is how thick it is.
  if (isLine(item)) return { x: 0, y: -(height || 1) / 2, width, height: height || 1 };
  if (height) return { x: 0, y: 0, width, height };
  if (item.type === 'qrcode') return { x: 0, y: 0, width, height: width };
  if (item.type !== 'text') return { x: 0, y: 0, width, height: 50 };
  const lines = (text || '').split('\n').length;
  const lineHeight = finite(item.lineHeight, lines > 1 ? 1.15 : 1);
  return { x: 0, y: 0, width, height: finite(item.size, 12) * lineHeight * lines + 2 * finite(item.padding, 0) };
};

const turn = (x: number, y: number, degrees: number): [number, number] => {
  const angle = degrees * Math.PI / 180;
  return [x * Math.cos(angle) - y * Math.sin(angle), x * Math.sin(angle) + y * Math.cos(angle)];
};

/** The upright box around an element as it appears on the label. */
export const itemBounds = (item: CanvasItem): Box => {
  const box = localBox(item);
  const left = finite(item.x, 0), top = finite(item.y, 0), rotation = finite(item.rotation, 0);
  if (!rotation) return { ...box, x: left + box.x, y: top + box.y };
  const corners = [box.x, box.x + box.width].flatMap(x => [box.y, box.y + box.height].map(y => turn(x, y, rotation)));
  const xs = corners.map(([x]) => x), ys = corners.map(([, y]) => y);
  const x = Math.min(...xs), y = Math.min(...ys);
  return { x: left + x, y: top + y, width: Math.max(...xs) - x, height: Math.max(...ys) - y };
};

/** The box around several elements. */
export const boundsOf = (items: CanvasItem[]): Box => {
  const boxes = items.map(itemBounds);
  const x = Math.min(...boxes.map(box => box.x)), y = Math.min(...boxes.map(box => box.y));
  return {
    x, y,
    width: Math.max(...boxes.map(box => box.x + box.width)) - x,
    height: Math.max(...boxes.map(box => box.y + box.height)) - y,
  };
};

export const overlaps = (a: Box, b: Box): boolean => (
  a.x <= b.x + b.width && b.x <= a.x + a.width && a.y <= b.y + b.height && b.y <= a.y + a.height
);

/** Say where an element of a group lies on the label. */
export const outOfGroup = (child: CanvasItem, group: CanvasItem): Pick<CanvasItem, 'x' | 'y' | 'rotation'> => {
  const rotation = finite(group.rotation, 0);
  const [x, y] = turn(finite(child.x, 0), finite(child.y, 0), rotation);
  return { x: finite(group.x, 0) + x, y: finite(group.y, 0) + y, rotation: finite(child.rotation, 0) + rotation };
};

const SCALED = [
  'x', 'y', 'width', 'height', 'size', 'padding', 'border_thickness',
  'strokeWidth', 'icon_size', 'icon_x', 'icon_y', 'text_x', 'text_y'
] as const;

/** Make an element and everything in it larger or smaller, including its distance from the corner. */
export const scaleItem = (item: CanvasItem, scale: number): CanvasItem => {
  const next: CanvasItem = { ...item };
  if (scale !== 1) {
    // An element without a size is drawn in this many dots at any resolution.
    next.width ||= 100;
    // The height of a text follows from its text, and a QR code is square.
    if (item.type === 'text') next.size ||= 12;
    else if (item.type !== 'qrcode') next.height ||= isLine(item) ? 1 : 50;
  }
  for (const key of SCALED) {
    const value = next[key];
    if (typeof value === 'number' && Number.isFinite(value)) next[key] = value * scale;
  }
  if (Array.isArray(item.children)) next.children = item.children.map(child => scaleItem(child, scale));
  return next;
};

/** Codes and pictures would be distorted, and the contents of the others have a layout of their own. */
export const keepsShape = (item: CanvasItem): boolean => ['qrcode', 'image', 'group', 'icon_text'].includes(item.type);

const MIN_SIZE = 5;

/** Apply what the handles around an element did. Its position stays for the caller to set. */
export const resizeItem = (item: CanvasItem, scaleX: number, scaleY: number): CanvasItem => {
  const { width, height } = localBox(item);
  if (keepsShape(item)) {
    const scale = Math.max(Math.sqrt(Math.abs(scaleX * scaleY)), MIN_SIZE / Math.max(width, height));
    return { ...scaleItem({ ...item, width, height }, scale), x: item.x, y: item.y };
  }
  return {
    ...item,
    width: Math.max(MIN_SIZE, width * Math.abs(scaleX)),
    height: Math.max(isLine(item) ? 1 : MIN_SIZE, height * Math.abs(scaleY)),
  };
};

/** Move an element to the middle of the label. */
export const centreItem = (item: CanvasItem, width: number, height: number): { x: number; y: number } => {
  const bounds = itemBounds(item);
  return {
    x: finite(item.x, 0) + (width - bounds.width) / 2 - bounds.x,
    y: finite(item.y, 0) + (height - bounds.height) / 2 - bounds.y,
  };
};

/** Make an element as large as the label without distorting it or making a line thicker. */
export const fillLabel = (item: CanvasItem, width: number, height: number): CanvasItem => {
  const isTurned = Math.round(finite(item.rotation, 0) / 90) % 2 !== 0;
  const filled = { ...item };
  if (keepsShape(item)) {
    const bounds = itemBounds(item);
    Object.assign(filled, scaleItem({ ...item, ...sizeOf(item) }, Math.min(width / bounds.width, height / bounds.height)));
  } else {
    filled.width = isTurned ? height : width;
    if (!isLine(item)) filled.height = isTurned ? width : height;
  }
  const centre = centreItem(filled, width, height);
  if (!isLine(item)) return { ...filled, ...centre };
  return isTurned ? { ...filled, y: centre.y } : { ...filled, x: centre.x };
};

const sizeOf = (item: CanvasItem): { width: number; height: number } => {
  const { width, height } = localBox(item);
  return { width, height };
};

/** Find the free spot nearest to where an element stands now, straight above or below it. */
const freeShift = (item: CanvasItem, width: number, height: number, others: CanvasItem[]): number | undefined => {
  const gap = 8;
  const box = itemBounds(item);
  const at = (shift: number): Box => ({ ...box, y: box.y + shift });
  // A frame or a background lies around the new element, not in its way.
  const isAround = (other: CanvasItem, bounds: Box): boolean => {
    const isBackground = (other.type === 'shape' || other.type === 'image') && bounds.width >= width * 0.9 && bounds.height >= height * 0.9;
    const isFrame = other.type === 'shape' && other.fill === 'transparent' && bounds.width * bounds.height > box.width * box.height;
    return (isBackground || isFrame) && bounds.x <= box.x && bounds.y <= box.y
      && bounds.x + bounds.width >= box.x + box.width && bounds.y + bounds.height >= box.y + box.height;
  };
  const taken = others.filter(other => !isAround(other, itemBounds(other))).map(itemBounds);
  return [0, ...taken.flatMap(({ y, height: tall }) => [y + tall + gap - box.y, y - gap - box.height - box.y])]
    .filter(shift => at(shift).y >= 0 && at(shift).y + box.height <= height && !taken.some(other => overlaps(at(shift), other)))
    .sort((a, b) => Math.abs(a) - Math.abs(b))[0];
};

/** Put a new element in the middle of the label, no larger than the label and clear of what lies there. */
export const placeItem = (item: CanvasItem, width: number, height: number, others: CanvasItem[] = []): CanvasItem => {
  const box = localBox(item);
  const isFullWidth = item.type === 'text' || item.type === 'html';
  // Anything else gets a margin, because codes do not scan without one.
  const room = isFullWidth ? 1 : 0.9;
  const across = Math.min(1, width * room / box.width), down = Math.min(1, height * room / box.height);
  const sized = keepsShape(item) ? scaleItem(item, Math.min(across, down)) : { ...item, width: box.width * across };
  if (!keepsShape(item) && !isLine(item)) {
    if (item.height) sized.height = box.height * down;
    if (item.size) sized.size = finite(item.size, 12) * down;
  }
  const placed = { ...sized, ...centreItem(sized, width, height) };
  const shift = freeShift(placed, width, height, others);
  if (shift !== undefined) return { ...placed, y: placed.y + shift };
  const step = 16, bottom = height - localBox(placed).height;
  while (placed.y + step <= bottom && others.some(other => other.x === placed.x && other.y === placed.y)) placed.y += step;
  return placed;
};

const isCode = (item: CanvasItem): boolean => item.type === 'qrcode' || item.type === 'barcode';

/** Say whether the label cuts off so much of an element that it cannot be meant. */
export const isCutOff = (item: CanvasItem, width: number, height: number): boolean => {
  const box = itemBounds(item);
  const visible = Math.max(0, Math.min(width, box.x + box.width) - Math.max(0, box.x))
    * Math.max(0, Math.min(height, box.y + box.height) - Math.max(0, box.y));
  // A code is useless without its edge. A picture may be larger than the label that it covers.
  if (isCode(item)) return visible < box.width * box.height * 0.99;
  return visible < box.width * box.height * 0.5 && visible < width * height * 0.9;
};

/** Bring elements inside the label together, making them smaller only if they have to be. */
export const fitItems = (items: CanvasItem[], width: number, height: number): CanvasItem[] => {
  const start = boundsOf(items);
  const scale = Math.min(1, width / start.width, height / start.height);
  const inside = (at: number, size: number, span: number): number => Math.max(0, Math.min(at, span - size * scale));
  const left = inside(start.x, start.width, width), top = inside(start.y, start.height, height);
  return items.map(item => ({
    ...scaleItem(item, scale),
    x: left + (finite(item.x, 0) - start.x) * scale,
    y: top + (finite(item.y, 0) - start.y) * scale,
  }));
};

export type Arrangement = 'left' | 'centre' | 'right' | 'top' | 'middle' | 'bottom' | 'across' | 'down';

/** Line elements up with each other, or leave equal gaps between them. */
export const arrangeItems = (items: CanvasItem[], how: Arrangement): CanvasItem[] => {
  const whole = boundsOf(items);
  const isAcross = ['left', 'centre', 'right', 'across'].includes(how);
  const [at, size] = isAcross ? ['x', 'width'] as const : ['y', 'height'] as const;
  const move = (item: CanvasItem, target: number): CanvasItem => ({ ...item, [at]: finite(item[at], 0) + target - itemBounds(item)[at] });
  if (how === 'across' || how === 'down') {
    const order = [...items].sort((a, b) => itemBounds(a)[at] - itemBounds(b)[at]);
    const gap = (whole[size] - order.reduce((sum, item) => sum + itemBounds(item)[size], 0)) / Math.max(1, items.length - 1);
    let next = whole[at];
    const targets = new Map(order.map(item => {
      const target = next;
      next += itemBounds(item)[size] + gap;
      return [item.id, target];
    }));
    return items.map(item => move(item, targets.get(item.id) ?? itemBounds(item)[at]));
  }
  const share = { left: 0, top: 0, centre: 0.5, middle: 0.5, right: 1, bottom: 1 }[how];
  return items.map(item => move(item, whole[at] + (whole[size] - itemBounds(item)[size]) * share));
};
