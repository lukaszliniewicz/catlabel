import { expect, test } from 'vitest';
import { currentZoom, limitZoom, nextZoom } from './zoom';

const fit = (canvasWidth, canvasHeight, width = 800, height = 600) => currentZoom({ zoomScale: null, viewSize: { width, height }, canvasWidth, canvasHeight });

test('a label opens as large as the window allows', () => {
  expect(fit(384, 384)).toBeCloseTo(600 / 464, 2);
  expect(fit(2400, 96), 'a banner is shown in full').toBeCloseTo(800 / 2480, 2);
  expect(fit(384, 700)).toBeCloseTo(600 / 780, 2);
  expect(fit(384, 4000), 'a receipt stays legible and scrolls').toBe(0.5);
  expect(fit(96, 96), 'a tiny label is not blown up').toBe(2);
  expect(fit(384, 384, 0, 0), 'before the window is measured').toBe(1);
});

test('a chosen zoom wins, and steps pass through 100%', () => {
  const view = { viewSize: { width: 800, height: 600 }, canvasWidth: 384, canvasHeight: 384 };
  expect(currentZoom({ ...view, zoomScale: 3 })).toBe(3);
  expect(currentZoom({ ...view, zoomScale: null })).toBe(fit(384, 384));
  expect(nextZoom(1.29, 1)).toBe(1.5);
  expect(nextZoom(1.25, -1)).toBe(1);
  expect(nextZoom(5, 1)).toBe(5);
  expect(limitZoom(nextZoom(0.05, -1)), 'zooming out of a long banner').toBe(0.05);
});
