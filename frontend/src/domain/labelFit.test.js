import { describe, expect, test } from 'vitest';
import { labelFit, printWidthPx, suitsPrinter } from './labelFit';

const d110 = { width_px: 96, label_width_px: 120, media_type: 'pre-cut', dpi: 203 };
const roll = { width_px: 384, media_type: 'continuous', dpi: 203 };
const canvas = (canvasWidth, canvasHeight, isRotated = false, splitMode = false) => ({ canvasWidth, canvasHeight, isRotated, splitMode });

describe('labelFit', () => {
  test('measures the side that spans the print head', () => {
    expect(labelFit(canvas(320, 96, true), d110)).toEqual({ kind: 'fits' });
    expect(labelFit(canvas(320, 96), d110)).toEqual({ kind: 'shrinks', scale: 0.3, fitsTurned: true, canSplit: false });
    expect(labelFit(canvas(384, 384), d110)).toEqual({ kind: 'shrinks', scale: 0.25, fitsTurned: false, canSplit: false });
  });

  test('keeps the size of a label whose margins lie beside the head', () => {
    expect(labelFit(canvas(240, 120, true), d110)).toEqual({ kind: 'margins', marginPx: 12 });
  });

  test('counts strips on a roll, and never cuts pre-cut labels', () => {
    expect(labelFit(canvas(840, 1180, false, true), roll)).toEqual({ kind: 'strips', count: 3 });
    expect(labelFit(canvas(840, 1180), roll)).toMatchObject({ kind: 'shrinks', canSplit: true });
    expect(labelFit(canvas(840, 1180, false, true), d110)).toEqual({ kind: 'blocked' });
  });

  test('goes by the chosen paper', () => {
    const printer = { ...roll, width_px: 1600, papers: [{ key: 'small', width_px: 400 }, { key: 'old' }] };
    expect(printWidthPx(printer, 'small')).toBe(400);
    expect(printWidthPx(printer, 'old')).toBe(1600);
    expect(labelFit(canvas(800, 100), printer, 'small')).toMatchObject({ kind: 'shrinks', scale: 0.5 });
  });
});

describe('papers of their own kind', () => {
  const folder = { ...roll, width_px: 1616, papers: [{ key: 'folder', width_px: 1616, height_px: 2300 }] };
  // This roll is fed sideways, so a design that reads across arrives turned.
  const sideways = { ...roll, width_px: 88, papers: [{ key: 'roll', width_px: 88, rotation: 270 }, { key: 'tag', width_px: 88, height_px: 280, rotation: 270 }] };

  test('paper of a fixed size takes no strips and no longer labels', () => {
    expect(labelFit(canvas(1616, 2300), folder)).toEqual({ kind: 'fits' });
    expect(labelFit(canvas(3200, 2000), folder)).toEqual({ kind: 'shrinks', scale: 0.505, fitsTurned: false, canSplit: false });
    expect(labelFit(canvas(3200, 2000, false, true), folder)).toEqual({ kind: 'blocked' });
    expect(labelFit(canvas(1000, 4600), folder)).toMatchObject({ kind: 'shrinks', scale: 0.5 });
  });

  test('a paper that turns the label is counted with the rotation of the design', () => {
    expect(labelFit(canvas(280, 88), sideways)).toEqual({ kind: 'fits' });
    expect(labelFit(canvas(280, 88, true), sideways)).toMatchObject({ kind: 'shrinks', fitsTurned: true });
    expect(labelFit(canvas(280, 88), sideways, 'tag')).toEqual({ kind: 'fits' });
    expect(suitsPrinter({ width_mm: 35, height_mm: 11, is_rotated: false, media_type: 'any' }, sideways, 'tag')).toBe(true);
    expect(suitsPrinter({ width_mm: 35, height_mm: 11, is_rotated: true, media_type: 'any' }, sideways, 'tag')).toBe(false);
    expect(suitsPrinter({ width_mm: 50, height_mm: 11, is_rotated: false, media_type: 'any' }, sideways, 'tag')).toBe(false);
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
