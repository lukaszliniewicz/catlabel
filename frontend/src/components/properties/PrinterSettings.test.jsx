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
const save = () => act(() => [...container.querySelectorAll('button')].find(button => button.textContent.includes('Save Printer Settings')).click());
const edit = changes => act(() => useStore.setState(state => ({ printerProfile: { ...state.printerProfile, ...changes } })));
const sent = (api, call = 0) => JSON.parse(api.mock.calls[call][1].body);
test('pending and failed saves never announce success and retain the edited profile', async () => {
  let reject;
  const api = vi.spyOn(apiClient, 'apiJson').mockImplementation(() => new Promise((_resolve, fail) => { reject = fail; }));
  await mount(); await edit({ energy: 4 }); await save();
  expect(container.textContent).toContain('Saving printer settings'); expect(container.textContent).not.toContain('settings saved');
  await act(() => reject(new Error('Printer profile rejected')));
  expect(container.querySelector('[role=alert]').textContent).toBe('Printer profile rejected');
  expect(container.textContent).not.toContain('settings saved'); expect(useStore.getState().printerProfile.energy).toBe(4);
  await save(); expect(sent(api, 1)).toEqual({ energy: 4 });
});
test('only edited settings are sent and edits made during the request stay unsaved', async () => {
  let resolve;
  const api = vi.spyOn(apiClient, 'apiJson').mockImplementation(() => new Promise(done => { resolve = done; }));
  await mount(); await edit({ energy: 4 }); await save();
  expect(api.mock.calls[0][0]).toBe('/api/printers/printer-a/profile'); expect(sent(api)).toEqual({ energy: 4 });
  await edit({ energy: 5 }); await act(() => resolve(profile));
  expect(container.textContent).toContain('changed since the last save'); expect(useStore.getState().printerProfile.energy).toBe(5);
  await save(); expect(sent(api, 1)).toEqual({ energy: 5 });
});
test('saving without edits does not store the defaults on display', async () => {
  const api = vi.spyOn(apiClient, 'apiJson');
  await mount(); await save();
  expect(api).not.toHaveBeenCalled(); expect(container.textContent).toContain('Printer settings saved');
});
test('older printer save cannot replace a later printer acknowledgement', async () => {
  const pending = [];
  vi.spyOn(apiClient, 'apiJson').mockImplementation(() => new Promise(resolve => pending.push(resolve)));
  await mount(); await edit({ energy: 4 }); await save();
  const other = { ...shown, energy: 2 };
  await act(() => useStore.setState({ selectedPrinter: 'printer-b', printerProfile: other, savedPrinterProfile: other }));
  await edit({ energy: 5 }); await save(); await act(() => pending[1](profile));
  expect(container.textContent).toContain('Printer settings saved');
  await act(() => pending[0](profile));
  expect(container.textContent).toContain('Printer settings saved'); expect(container.textContent).not.toContain('changed since');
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
