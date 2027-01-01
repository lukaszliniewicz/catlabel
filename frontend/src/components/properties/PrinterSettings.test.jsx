import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { beforeEach, afterEach, expect, test, vi } from 'vitest';
import { useStore } from '../../store';
import * as apiClient from '../../utils/apiClient';
import PrinterSettings from './PrinterSettings';
let root, container;
const original = useStore.getState();
const profile = { id: 1, name: null, mac_address: 'printer-a', transport: 'BLE', default_darkness: 3, speed: 0, energy: 3, feed_lines: 50, paper_mode: null };
const shown = { speed: 0, energy: 3, feed_lines: 50, paper_mode: null };
const capabilities = { density: { available: true, min: 1, max: 5 } };
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  useStore.setState({ ...original, selectedPrinter: 'printer-a', selectedPrinterInfo: { capabilities }, printerProfile: shown, savedPrinterProfile: shown }, true);
  container = document.createElement('div'); document.body.append(container); root = createRoot(container);
});
afterEach(async () => { await act(() => root.unmount()); container.remove(); useStore.setState(original, true); vi.restoreAllMocks(); });
const mount = () => act(() => root.render(<PrinterSettings />));
const choose = value => act(() => {
  const select = container.querySelector('select[name=energy]');
  select.value = value; select.dispatchEvent(new Event('change', { bubbles: true }));
});
const requests = () => {
  const pending = [];
  const api = vi.spyOn(apiClient, 'apiJson').mockImplementation((url, options) => new Promise((resolve, reject) => pending.push({
    url, sent: options?.body && JSON.parse(options.body), resolve: () => act(async () => resolve(profile)), reject: error => act(async () => reject(error))
  })));
  return { api, pending };
};
test('each change is saved by itself and never together with the defaults on display', async () => {
  const { pending } = requests();
  await mount(); expect(container.textContent).toContain('saved for this printer as you make them');
  await choose('4');
  expect(pending).toMatchObject([{ url: '/api/printers/printer-a/profile', sent: { energy: 4 } }]);
  expect(container.textContent).toContain('Saving printer settings'); expect(container.textContent).not.toContain('settings saved');
  await pending[0].resolve();
  expect(container.textContent).toContain('Printer settings saved');
});
test('changes made during a save follow it in order, including a change back', async () => {
  const { pending } = requests();
  await mount(); await choose('4'); await choose('5'); await choose('3');
  expect(pending).toHaveLength(1);
  await pending[0].resolve();
  expect(pending[1].sent).toEqual({ energy: 3 });
  await pending[1].resolve();
  expect(pending).toHaveLength(2); expect(container.textContent).toContain('Printer settings saved');
});
test('a failed save keeps the change, says so and can be repeated', async () => {
  const { pending } = requests();
  await mount(); await choose('4'); await pending[0].reject(new Error('Printer profile rejected'));
  expect(container.querySelector('[role=alert]').textContent).toContain('Printer profile rejected');
  expect(container.textContent).not.toContain('settings saved'); expect(useStore.getState().printerProfile.energy).toBe(4);
  await act(() => container.querySelector('[role=alert] button').click());
  expect(pending[1].sent).toEqual({ energy: 4 }); await pending[1].resolve();
  expect(container.querySelector('[role=alert]')).toBeNull();
});
test('a change that may have been stored is sent again after changing it back', async () => {
  const { pending } = requests();
  await mount(); await choose('4'); await pending[0].reject(new Error('answer lost')); await choose('3');
  expect(pending[1].sent).toEqual({ energy: 3 });
  await pending[1].resolve();
  expect(container.querySelector('[role=alert]')).toBeNull(); expect(container.textContent).toContain('Printer settings saved');
});
test('another printer waits until the changes of the previous one are stored', async () => {
  const { pending } = requests();
  await mount(); await choose('4');
  let selected;
  await act(async () => { selected = useStore.getState().setSelectedPrinter('printer-b', { dpi: 203, capabilities }); });
  expect(useStore.getState().selectedPrinter).toBe('printer-a');
  await pending[0].resolve();
  expect(pending.map(({ url, sent }) => [url, sent])).toEqual([
    ['/api/printers/printer-a/profile', { energy: 4 }], ['/api/printers/printer-b/profile', undefined]
  ]);
  await pending[1].resolve(); await act(() => selected);
  expect(useStore.getState()).toMatchObject({ selectedPrinter: 'printer-b', printerProfile: { energy: 3 } });
});
test('printing waits for changed settings and stops when they cannot be stored', async () => {
  const { pending } = requests();
  await mount(); await choose('4');
  let printing;
  await act(async () => { printing = useStore.getState().printPages([0]); });
  expect(useStore.getState().isPreparingForPrint).toBe(false);
  await pending[0].reject(new Error('offline')); await act(() => printing);
  expect(useStore.getState()).toMatchObject({ isPreparingForPrint: false, apiError: expect.stringContaining('Nothing was printed') });
  await act(async () => { printing = useStore.getState().printPages([0]); });
  await pending[1].resolve(); await act(() => printing);
  expect(useStore.getState().isPreparingForPrint).toBe(true);
});
test('settings stay locked until the selected printer has loaded', async () => {
  let load;
  vi.spyOn(apiClient, 'apiJson').mockImplementation(() => new Promise(resolve => { load = resolve; }));
  await mount();
  let selected;
  await act(() => { selected = useStore.getState().setSelectedPrinter('printer-b', { dpi: 203, capabilities }); });
  expect(container.querySelector('select[name=energy]').disabled).toBe(true);
  await act(async () => { load({ ...profile, mac_address: 'printer-b', energy: 5 }); await selected; });
  expect(container.querySelector('select[name=energy]').disabled).toBe(false);
  expect(container.querySelector('select[name=energy]').value).toBe('5');
});
test('dithering reflects external store changes without an unrelated panel render', async () => {
  await mount(); await act(() => useStore.getState().setDither(false));
  expect(container.querySelector('input[type=checkbox]').checked).toBe(false);
});

test('PD01 explains its speed limitation without advertising an unsupported default', async () => {
  useStore.setState({ selectedPrinterInfo: { protocol_family: 'v5g', capabilities: {
    speed: { available: false }, density: { available: true, scale: 'raw', min: 1, max: 200, default: 130 } } } });
  await mount();
  expect(container.textContent).toContain('does not expose a speed control');
  expect(container.textContent).toContain('Density 130');
  expect(container.textContent).not.toContain('Speed Auto');
  expect(container.querySelector('input[name=speed]')).toBeNull();
});

test('a printer without a default darkness offers Auto and shows it', async () => {
  useStore.setState({ printerProfile: { ...shown, energy: 0 }, selectedPrinterInfo: { capabilities: { density: { available: true, min: 1, max: 5, default: null, allow_auto: true, scale: 'level' } } } });
  await mount();
  const select = container.querySelector('select[name=energy]');
  expect(select.selectedOptions[0].textContent).toBe('Auto');
  expect([...select.options].map(option => option.textContent)).toContain('3 - Normal');
});

test('a printer with several papers of one type lets the user choose the exact one', async () => {
  const papers = [['roll_216', '216 mm roll', 'plain'], ['roll_56', '56 mm roll', 'plain'], ['a5', 'A5 sheet', 'folder']].map(([key, label, paper_mode]) => ({ key, label, paper_mode }));
  useStore.setState({ printerProfile: { ...shown, paper_mode: 'plain', paper_preset: 'roll_216' }, savedPrinterProfile: { ...shown, paper_mode: 'plain', paper_preset: 'roll_216' }, selectedPrinterInfo: {
    capabilities, papers, supported_paper_modes: [{ value: 'plain', label: 'Plain roll' }, { value: 'folder', label: 'Folder' }] } });
  const { pending } = requests(); await mount();
  const select = container.querySelector('select[name=paper_preset]');
  expect(container.querySelector('select[name=paper_mode]')).toBeNull();
  expect([...select.querySelectorAll('optgroup')].map(group => [group.label, group.children.length])).toEqual([['Plain roll', 2], ['Folder', 1]]);
  await act(() => { select.value = 'a5'; select.dispatchEvent(new Event('change', { bubbles: true })); });
  expect(pending[0].sent).toEqual({ paper_mode: 'folder', paper_preset: 'a5' });
  await pending[0].resolve();
});
