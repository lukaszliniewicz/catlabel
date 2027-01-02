import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { useStore } from '../store';
import LabelFitNotice from './LabelFitNotice';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const d110 = { width_px: 96, label_width_px: 120, media_type: 'pre-cut', dpi: 203 };
const roll = { width_px: 384, media_type: 'continuous', dpi: 203 };
let container;
let root;

beforeEach(() => {
  container = document.body.appendChild(document.createElement('div'));
  root = createRoot(container);
});
afterEach(() => { act(() => root.unmount()); container.remove(); });

const show = (printer, canvas, onChooseSize = () => {}) => {
  useStore.setState({ selectedPrinterInfo: printer, currentDpi: 203, isRotated: false, splitMode: false, items: [], pageLayouts: [], ...canvas });
  act(() => root.render(<LabelFitNotice onChooseSize={onChooseSize} />));
};
const button = name => [...container.querySelectorAll('button')].find(({ textContent }) => textContent === name);
const click = name => act(() => button(name).click());

test('says nothing when the label fits or no printer is chosen', () => {
  show(d110, { canvasWidth: 320, canvasHeight: 96, isRotated: true });
  expect(container.textContent).toBe('');
  show(null, { canvasWidth: 2000, canvasHeight: 96 });
  expect(container.textContent).toBe('');
});

test('turns a label whose other side fits', () => {
  show(d110, { canvasWidth: 320, canvasHeight: 96 });
  expect(container.textContent).toContain('The label is 40 mm across, but this printer prints 12 mm. It will shrink to 30% of its size.');
  expect(button('Print in strips')).toBeUndefined();
  click('Turn it to fit');
  expect(useStore.getState()).toMatchObject({ canvasWidth: 320, canvasHeight: 96, isRotated: true });
  expect(container.textContent).toBe('');
});

test('offers strips on a roll, and a choice of sizes', () => {
  const chooseSize = vi.fn();
  show(roll, { canvasWidth: 839, canvasHeight: 1183 }, chooseSize);
  expect(button('Turn it to fit')).toBeUndefined();
  click('Choose a size');
  expect(chooseSize).toHaveBeenCalledOnce();
  click('Print in strips');
  expect(container.textContent).toContain('Prints as 3 strips');
});

test('turns strips off where the paper does not allow them', () => {
  show(d110, { canvasWidth: 320, canvasHeight: 96, splitMode: true });
  expect(container.textContent).toContain('this printer prints 12 mm. Labels of a fixed size cannot be printed in strips.');
  click('Turn strips off');
  expect(useStore.getState().splitMode).toBe(false);
  expect(container.textContent).toContain('It will shrink to 30%');
});

test('compares both sides with a sheet', () => {
  show({ ...roll, width_px: 1616, papers: [{ key: 'folder', width_px: 1616, height_px: 2300 }] }, { canvasWidth: 1616, canvasHeight: 4600 });
  expect(container.textContent).toContain('The label is 202.2 mm by 575.6 mm, but this paper takes 202.2 mm by 287.8 mm. It will shrink to 50% of its size.');
  expect(button('Print in strips')).toBeUndefined();
});

test('explains the margins of a wider label', () => {
  show(d110, { canvasWidth: 240, canvasHeight: 120, isRotated: true });
  expect(container.textContent).toBe('This printer prints 12 mm of the 15 mm label. The shaded edges stay blank.');
  expect(container.querySelector('button')).toBeNull();
});
