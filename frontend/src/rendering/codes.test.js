import { beforeEach, expect, test, vi } from 'vitest';
import { codeProblem, renderCode } from './codes';

let boxes, sizes;
beforeEach(() => {
  boxes = []; sizes = [];
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(function getContext() {
    sizes.push([this.width, this.height]);
    return { set fillStyle(colour) { this.isInk = colour === 'black'; }, fillRect(...box) { if (this.isInk) boxes.push(box); } };
  });
  vi.spyOn(HTMLCanvasElement.prototype, 'toDataURL').mockReturnValue('data:image/png;base64,code');
});

test('the bars of a code are whole dots wide, equal and in the middle', async () => {
  await renderCode('barcode', 'SKU-00012345', 'code128', 384.4, 50);
  expect(sizes).toEqual([[384, 50]]);
  const narrowest = Math.min(...boxes.map(([, , width]) => width));
  expect(narrowest).toBe(2);
  expect(boxes.every(([x, y, width, height]) => Number.isInteger(x) && width % narrowest === 0 && y === 0 && height === 50)).toBe(true);
  const [left] = boxes[0], [x, , width] = boxes.at(-1);
  expect(Math.abs(left - (384 - x - width))).toBeLessThanOrEqual(1);
});

test('the squares of a QR code are square and all the same', async () => {
  await renderCode('qrcode', 'https://example.com/label', '', 120, 90);
  expect(new Set(boxes.map(box => box.slice(2).join()))).toEqual(new Set(['3,3']));
  expect(Math.min(...boxes.map(([, y]) => y))).toBeGreaterThanOrEqual(3);
});

test('a code that is too long for its box is drawn all the same, and says so', async () => {
  await renderCode('barcode', 'SKU-00012345', 'code128', 100, 50);
  expect(boxes[0][0]).toBe(0);
  const [x, , width] = boxes.at(-1); expect(x + width).toBe(100);
  expect(await codeProblem('barcode', 'SKU-00012345', 'code128', 190, 50)).toContain('may not scan');
  expect(await codeProblem('barcode', 'SKU-00012345', 'code128', 384, 50)).toBe('');
});

test('mistakes are explained in words', async () => {
  expect(await codeProblem('barcode', '590', 'ean13', 300, 50)).toBe('EAN-13 must be 12 or 13 digits');
  expect(await codeProblem('barcode', 'ąę', 'code39', 300, 50)).toMatch(/^Code 39 must contain only digits/);
  expect(await codeProblem('qrcode', '', '', 90, 90)).toContain('needs some content');
  await expect(renderCode('barcode', '590', 'ean13', 300, 50)).rejects.toThrow(/^EAN-13 must be/);
});

test('copies of a code are drawn once', async () => {
  await Promise.all(Array.from({ length: 100 }, () => renderCode('barcode', 'COPIED', 'code39', 300, 40)));
  expect(sizes).toHaveLength(1);
});
