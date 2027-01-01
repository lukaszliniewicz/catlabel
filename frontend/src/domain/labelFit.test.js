import { describe, expect, test } from 'vitest';
import { labelFit, printWidthPx, suitsPrinter } from './labelFit';

const d110 = { width_px: 96, label_width_px: 120, media_type: 'pre-cut', dpi: 203 };
const roll = { width_px: 384, media_type: 'continuous', dpi: 203 };
const canvas = (canvasWidth, canvasHeight, isRotated = false, splitMode = false) => ({ canvasWidth, canvasHeight, isRotated, splitMode });

describe('labelFit', () => {
  test('measures the side that spans the print head', () => {
    expect(labelFit(canvas(320, 96, true), d110)).toEqual({ kind: 'fits' });
    expect(labelFit(canvas(320, 96), d110)).toEqual({ kind: 'shrinks', scale: 0.3, fitsTurned: true });
    expect(labelFit(canvas(384, 384), d110)).toEqual({ kind: 'shrinks', scale: 0.25, fitsTurned: false });
  });

  test('keeps the size of a label whose margins lie beside the head', () => {
    expect(labelFit(canvas(240, 120, true), d110)).toEqual({ kind: 'margins', marginPx: 12 });
  });

  test('counts strips on a roll, and never cuts pre-cut labels', () => {
    expect(labelFit(canvas(840, 1180, false, true), roll)).toEqual({ kind: 'strips', count: 3 });
    expect(labelFit(canvas(840, 1180, false, true), d110).kind).toBe('shrinks');
  });

  test('goes by the chosen paper', () => {
    const printer = { ...roll, width_px: 1600, papers: [{ key: 'small', width_px: 400 }, { key: 'old' }] };
    expect(printWidthPx(printer, 'small')).toBe(400);
    expect(printWidthPx(printer, 'old')).toBe(1600);
    expect(labelFit(canvas(800, 100), printer, 'small')).toMatchObject({ kind: 'shrinks', scale: 0.5 });
  });
});

describe('suitsPrinter', () => {
  const preset = (width_mm, height_mm, is_rotated, media_type = 'pre-cut') => ({ width_mm, height_mm, is_rotated, media_type });

  test('compares the side across the head and the paper type', () => {
    expect(suitsPrinter(preset(40, 12, true), d110)).toBe(true);
    expect(suitsPrinter(preset(30, 15, true), d110)).toBe(true);
    expect(suitsPrinter(preset(50, 30, false), d110)).toBe(false);
    expect(suitsPrinter(preset(40, 12, true, 'continuous'), d110)).toBe(false);
    expect(suitsPrinter(preset(48, 60, false, 'any'), roll)).toBe(true);
    expect(suitsPrinter(preset(40, 12, true, 'continuous'), roll)).toBe(false);
  });
});
