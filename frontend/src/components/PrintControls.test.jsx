import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { beforeEach, afterEach, expect, test, vi } from 'vitest';
import { useStore } from '../store';
import PrintControls from './PrintControls';
import PrintPanel from './PrintPanel';

let root;
let container;
const original = useStore.getState();
const printer = { name: 'D11', model_id: 'd11', width_mm: 12, width_px: 96, label_width_px: 120, dpi: 203, media_type: 'pre-cut', transport: 'ble', capabilities: {} };
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  useStore.setState({ ...original, selectedPrinter: 'AA', selectedPrinterInfo: printer, currentDpi: 203, canvasWidth: 320, canvasHeight: 96, isRotated: true }, true);
  container = document.createElement('div'); document.body.append(container); root = createRoot(container);
});
afterEach(async () => { await act(() => root.unmount()); container.remove(); useStore.setState(original, true); vi.useRealTimers(); });
const mount = () => act(() => root.render(<><PrintControls /><PrintPanel /></>));
const button = text => [...container.querySelectorAll('button')].find(item => item.textContent === text);
const click = text => act(async () => button(text).click());
const panel = () => container.querySelector('[aria-label=Print]');

test('the button counts pages, rows of data and copies, and ticked labels narrow it down', async () => {
  useStore.setState({ pageLayouts: [0, 1, 2].map(pageIndex => ({ pageIndex })), batchRecords: [{}, {}], printCopies: 2 });
  await mount();
  expect(button('Print 12 labels')).toBeTruthy();
  await act(() => useStore.getState().togglePageForPrint(1));
  await click('Print 4 labels');
  expect(useStore.getState().pendingPrintJob).toMatchObject({ pageIndices: [1], copies: 2, printerName: 'D11' });
});

test('without a printer, Print opens the panel, which says what is missing', async () => {
  useStore.setState({ selectedPrinter: null, selectedPrinterInfo: null });
  await mount(); await click('Print label');
  expect(panel().textContent).toContain('Choose a printer first.');
  expect([...panel().querySelectorAll('button')].at(-1).disabled).toBe(true);
  expect(useStore.getState()).toMatchObject({ isPreparingForPrint: false, printProblem: null });
});

test('a label that would shrink is shown first and printed from the panel', async () => {
  useStore.setState({ isRotated: false });
  await mount(); await click('Print label');
  expect(useStore.getState().isPreparingForPrint).toBe(false);
  expect(panel().textContent).toContain('It will shrink to 30% of its size.');
  await act(async () => [...panel().querySelectorAll('button')].at(-1).click());
  expect(useStore.getState().isPreparingForPrint).toBe(true);
});

test('the panel prints the one label that was asked for', async () => {
  useStore.setState({ isRotated: false, pageLayouts: [0, 1].map(pageIndex => ({ pageIndex })) });
  await mount();
  await act(() => useStore.getState().requestPrint([1]));
  expect(useStore.getState().isPreparingForPrint).toBe(false);
  await act(async () => [...panel().querySelectorAll('button')].at(-1).click());
  expect(useStore.getState().pendingPrintJob.pageIndices).toEqual([1]);
});

test('preparation shows its progress and can be stopped without an error', async () => {
  await mount();
  await act(() => useStore.setState({ isPreparingForPrint: true, pendingPrintJob: { id: 88 }, printPreparationProgress: { completed: 1, total: 5 } }));
  expect(container.textContent).toContain('Preparing label 2 of 5…');
  expect(container.querySelector('progress').value).toBe(1);
  await click('Cancel');
  expect(useStore.getState()).toMatchObject({ pendingPrintJob: null, isPreparingForPrint: false, printPreparationProgress: null, printProblem: null, apiError: '' });
});

test('the receipt appears beside the button, goes by itself and stays in the panel', async () => {
  vi.useFakeTimers();
  await mount();
  await act(() => useStore.setState({ lastPrintReceipt: { status: 'submitted', submitted: 2, printerName: 'D11' } }));
  const visible = () => [...container.querySelectorAll('p')].some(item => item.textContent.startsWith('2 labels sent to D11.'));
  expect(visible()).toBe(true);
  await act(() => vi.advanceTimersByTime(12_000));
  expect(visible()).toBe(false);
  await click('D11');
  expect(visible()).toBe(true);
});

test('a failed print says what to do, and keeps the technical part folded', async () => {
  await mount();
  await act(() => useStore.setState({ printProblem: { message: 'The printer is out of paper.', advice: 'Load a roll and print again.', details: ['Stage: send'] } }));
  const alert = container.querySelector('[role=alert]');
  expect(alert.textContent).toContain('Load a roll and print again.');
  expect(alert.querySelector('details').open).toBe(false);
  await act(() => container.querySelector('[aria-label=Dismiss]').click());
  expect(container.querySelector('[role=alert]')).toBeNull();
});

test('Ctrl+P opens the panel, Escape closes it and goes back', async () => {
  await mount();
  button('D11').focus();
  await act(() => document.activeElement.dispatchEvent(new KeyboardEvent('keydown', { key: 'p', ctrlKey: true, bubbles: true, cancelable: true })));
  expect(document.activeElement).toBe(panel());
  await act(() => panel().dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })));
  expect(panel()).toBeNull();
  expect(document.activeElement).toBe(button('D11'));
});
