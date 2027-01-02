import { expect, test } from 'vitest';
import { buildElementChange, fitElementWidth } from './elementEditing';
const image = extra => ({ id: 'image', type: 'image', width: 200, height: 50, ...extra });

test('pictures keep their proportions', () => {
  expect(fitElementWidth(image(), 400)).toEqual({ x: 0, width: 400, height: 100, align: 'center' });
  expect(buildElementChange(image(), { name: 'width', value: 100, type: 'number' })).toEqual({ width: 100, height: 25 });
  expect(buildElementChange(image(), { name: 'height', value: 100, type: 'number' })).toEqual({ height: 100, width: 400 });
});

test.each(['', Infinity, NaN, true, 'invalid', '-1', '0'])('invalid width %s cannot corrupt image geometry', value => {
  expect(buildElementChange(image(), { name: 'width', value, type: 'number' })).toBeNull();
});

test('an image without a valid ratio updates one dimension safely', () => {
  expect(buildElementChange(image({ width: 0, height: 0 }), { name: 'width', value: 100, type: 'number' })).toEqual({ width: 100 });
});

test('ordinary text, checkbox and signed position changes retain their value types', () => {
  expect(buildElementChange(image(), { name: 'text', value: '12', type: 'text' })).toEqual({ text: '12' });
  expect(buildElementChange(image(), { name: 'invert', value: 'on', checked: true, type: 'checkbox' })).toEqual({ invert: true });
  expect(buildElementChange(image(), { name: 'x', value: '-12', type: 'number' })).toEqual({ x: -12 });
});


test('QR size changes update both axes in one valid patch', () => {
  const qr = { id: 'qr', type: 'qrcode', width: 20, height: 20 };
  expect(buildElementChange(qr, { name: 'width', value: 80, type: 'number' })).toEqual({ width: 80, height: 80 });
  expect(buildElementChange(qr, { name: 'width', value: 0, type: 'number' })).toBeNull();
});
