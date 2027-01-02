import { expect, test } from 'vitest';
import { arrangeItems, boundsOf, centreItem, fillLabel, fitItems, isCutOff, itemBounds, outOfGroup, placeItem, resizeItem, withDots } from './geometry';

const rect = extra => ({ id: 'rect', type: 'shape', shapeType: 'rect', x: 10, y: 20, width: 40, height: 20, ...extra });
const near = value => expect.closeTo(value, 6);

test('sizes in percent refer to the label, also inside a group', () => {
  const group = { id: 'g', type: 'group', x: '10%', width: '50%', children: [{ id: 'c', type: 'image', y: '25%', height: 'broken%' }] };
  expect(withDots(group, 400, 200)).toMatchObject({ x: 40, width: 200, children: [{ y: 50, height: 0 }] });
  expect(withDots(rect(), 400, 200)).toEqual(rect());
});

test('the bounds follow the turn of an element', () => {
  expect(itemBounds(rect())).toEqual({ x: 10, y: 20, width: 40, height: 20 });
  expect(itemBounds(rect({ rotation: 90 }))).toEqual({ x: near(-10), y: near(20), width: near(20), height: near(40) });
  expect(boundsOf([rect(), rect({ x: 100, y: 0 })])).toEqual({ x: 10, y: 0, width: 130, height: 40 });
});

test('missing sizes are those that the label shows', () => {
  const size = item => { const { width, height } = itemBounds({ x: 0, y: 0, ...item }); return [width, height]; };
  expect(size({ type: 'text', text: 'one\ntwo', size: 10, width: 100, invert: true })).toEqual([100, 23]);
  expect(size({ type: 'text', text: 'one', size: 10, padding: 3 })).toEqual([100, 16]);
  expect(size({ type: 'qrcode', width: 150 })).toEqual([150, 150]);
  expect(size({ type: 'barcode' })).toEqual([100, 50]);
  expect(itemBounds(rect({ shapeType: 'line', height: 4 })), 'a line lies around its position').toMatchObject({ y: 18, height: 4 });
});

test('centring moves the visible middle to the middle of the label', () => {
  expect(centreItem(rect(), 400, 200)).toEqual({ x: 180, y: 90 });
  const turned = rect({ rotation: 90 });
  expect(itemBounds({ ...turned, ...centreItem(turned, 400, 200) })).toMatchObject({ x: near(190), y: near(80) });
});

test('handles resize a box freely, a code as a square and a group with its contents', () => {
  expect(resizeItem(rect(), 2, 3)).toMatchObject({ width: 80, height: 60 });
  expect(resizeItem(rect({ shapeType: 'line', height: 2 }), 2, 1)).toMatchObject({ width: 80, height: 2 });
  expect(resizeItem({ id: 'q', type: 'qrcode', x: 5, y: 5, width: 50 }, 2, 2)).toMatchObject({ x: 5, y: 5, width: 100, height: 100 });
  const group = { id: 'g', type: 'group', x: 10, y: 10, width: 100, height: 50, children: [{ id: 't', type: 'text', x: 20, y: 5, size: 12 }] };
  expect(resizeItem(group, 2, 2)).toMatchObject({ x: 10, width: 200, height: 100, children: [{ x: 40, y: 10, size: 24 }] });
});

test('filling the label neither thickens a line nor distorts a code', () => {
  expect(fillLabel(rect(), 400, 200)).toMatchObject({ x: 0, y: 0, width: 400, height: 200 });
  const turned = fillLabel(rect({ rotation: 90 }), 400, 200);
  expect(itemBounds(turned)).toEqual({ x: near(0), y: near(0), width: near(400), height: near(200) });
  expect(fillLabel(rect({ shapeType: 'line', height: 4 }), 400, 200)).toMatchObject({ x: 0, y: 20, width: 400, height: 4 });
  expect(fillLabel({ id: 'q', type: 'qrcode', x: 0, y: 0, width: 50, height: 50 }, 400, 200)).toMatchObject({ x: 100, y: 0, width: 200, height: 200 });
});

test('elements stay where they are when their turned group is taken apart', () => {
  const group = { id: 'g', type: 'group', x: 100, y: 50, rotation: 90 };
  expect(outOfGroup({ id: 'c', x: 10, y: 20, rotation: 15 }, group)).toEqual({ x: near(80), y: near(60), rotation: 105 });
});

test('a new element lands inside the label, smaller if it has to be', () => {
  const code = { type: 'qrcode', width: 120, height: 120 };
  expect(placeItem(code, 384, 384)).toMatchObject({ x: 132, y: 132, width: 120, height: 120 });
  const small = placeItem(code, 320, 96);
  expect(small.width).toBeCloseTo(86.4);
  expect(small.width).toBe(small.height);
  expect(itemBounds(small).y).toBeGreaterThan(0);
  expect(placeItem({ type: 'barcode', width: 200, height: 50 }, 96, 320)).toMatchObject({ width: near(86.4), height: 50 });
  expect(placeItem({ type: 'text', text: 'Tea', size: 24, width: 320, height: 40 }, 320, 20)).toMatchObject({ x: 0, y: 0, width: 320, height: 20, size: 12 });
  expect(placeItem({ type: 'shape', shapeType: 'line', width: 100, height: 4 }, 50, 50)).toMatchObject({ width: 45, height: 4, y: 25 });
});

test('a new element does not hide one that was added before it', () => {
  const code = { type: 'qrcode', width: 120, height: 120 };
  const first = placeItem(code, 384, 600);
  const second = placeItem(code, 384, 600, [first]);
  expect(second, 'below it').toMatchObject({ x: 132, y: 368 });
  expect(placeItem(code, 384, 600, [first, second]), 'above both').toMatchObject({ y: 112 });
  expect(placeItem(code, 384, 200, [placeItem(code, 384, 200)]), 'aside without room').toMatchObject({ y: 56 });
  const frame = rect({ x: 0, y: 0, width: 384, height: 600 });
  expect(placeItem(code, 384, 600, [frame]), 'on a background').toMatchObject({ y: 240 });
  const inside = { x: 92, y: 200, width: 200, height: 200 };
  expect(placeItem(code, 384, 600, [rect({ ...inside, fill: 'transparent' })]), 'inside a frame').toMatchObject({ y: 240 });
  expect(placeItem(code, 384, 600, [rect({ ...inside, fill: 'black' })]), 'beside a filled shape').toMatchObject({ y: 408 });
});

test('only what the label really cuts off is reported', () => {
  expect(isCutOff(rect({ x: -15 }), 400, 200), 'a little over the edge').toBe(false);
  expect(isCutOff(rect({ x: -25 }), 400, 200)).toBe(true);
  expect(isCutOff(rect({ type: 'barcode', x: -2 }), 400, 200), 'a code needs its edges').toBe(true);
  expect(isCutOff(rect({ type: 'barcode', x: -8, y: 0, width: 416, height: 200 }), 400, 200), 'even one that covers the label').toBe(true);
  expect(isCutOff(rect({ type: 'image', x: -400, y: -400, width: 1200, height: 1200 }), 400, 200), 'a background').toBe(false);
});

test('fitting keeps the arrangement, and the size where there is room', () => {
  const pair = [rect({ id: 'a', x: 380, y: 20 }), rect({ id: 'b', x: 380, y: 60 })];
  expect(fitItems(pair, 400, 200)).toMatchObject([{ x: 360, y: 20, width: 40 }, { x: 360, y: 60, width: 40 }]);
  const wide = [rect({ id: 'a', x: 0, y: 0 }), rect({ id: 'b', x: 760, y: 0 })];
  expect(fitItems(wide, 400, 200)).toMatchObject([{ x: 0, width: 20, height: 10 }, { x: 380, width: 20, height: 10 }]);
});

test('elements line up by what is visible, and share the space between them', () => {
  const row = [rect({ id: 'a', x: 0 }), rect({ id: 'b', x: 50, width: 20 }), rect({ id: 'c', x: 200 })];
  const places = how => arrangeItems(row, how).map(({ x }) => x);
  expect(places('left')).toEqual([0, 0, 0]);
  expect(places('right')).toEqual([200, 220, 200]);
  expect(places('centre')).toEqual([100, 110, 100]);
  expect(places('across')).toEqual([0, 110, 200]);
  const turned = rect({ id: 'turned', x: 100, rotation: 90 });
  expect(itemBounds(arrangeItems([rect({ x: 0 }), turned], 'left')[1]).x).toBeCloseTo(0);
});
