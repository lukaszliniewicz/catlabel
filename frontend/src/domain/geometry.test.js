import { expect, test } from 'vitest';
import { boundsOf, centreItem, fillLabel, itemBounds, outOfGroup, resizeItem, withDots } from './geometry';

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
