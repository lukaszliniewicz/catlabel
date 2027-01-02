import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { beforeEach, afterEach, expect, test, vi } from 'vitest';
import { useStore } from '../store';
import * as apiClient from '../utils/apiClient';
import { ApiRequestError } from '../utils/apiErrors';
import OnboardingWizard from './OnboardingWizard';
import PrinterChooser from './PrinterChooser';

const original = useStore.getState();
let container;
let root;
const pd01 = { name: 'PD01', model_id: 'pd01_v5g', vendor: 'generic', protocol_family: 'v5g',
  vendor_display: 'Generic', capabilities: { speed: { available: false }, energy: { available: false }, density: { available: false }, feed: { available: false } },
  width_mm: 48.8, width_px: 384, dpi: 200, media_type: 'continuous' };
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  localStorage.clear();
  useStore.setState({ ...original, items: [], pageLayouts: [], manualPrinters: [],
    selectedPrinter: null, selectedPrinterInfo: null, onboardingComplete: false }, true);
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
});
afterEach(async () => {
  await act(() => root.unmount());
  container.remove();
  useStore.setState(original, true);
  vi.restoreAllMocks();
});
const device = { address: 'AA:BB:CC:DD:EE:01', display_address: 'AA:BB:CC:DD:EE:01', paired: false, transport: 'ble' };
const saved = { id: 1, name: null, mac_address: 'any', transport: 'BLE', default_darkness: 3, speed: null, energy: null, feed_lines: null, paper_mode: null };
/** Answer as the server does. Return what was sent. */
const server = ({ scan = {}, models = [], put = async () => saved, profile = saved } = {}) => {
  const sent = [];
  const api = vi.spyOn(apiClient, 'apiJson').mockImplementation(async (url, init) => {
    if (url.endsWith('supported_models')) return { models };
    if (url.endsWith('/scan')) return { devices: [], unrecognized: [], failures: [], ...scan };
    if (init?.method !== 'PUT') return profile;
    sent.push([url, JSON.parse(init.body)]);
    return put();
  });
  return { api, sent };
};
const button = text => [...document.querySelectorAll('button')].find(item => item.textContent.includes(text));
const mount = Component => act(() => root.render(<Component />));
const click = text => act(async () => button(text).click());
const models = () => vi.spyOn(apiClient, 'apiJson').mockImplementation(async url =>
  url.endsWith('supported_models') ? { models: [pd01,
    { ...pd01, name: 'Unwanted', model_id: 'other', protocol_family: 'classic' }] } : {
      id: 1, name: null, mac_address: 'manual-pd01_v5g', transport: 'BLE', default_darkness: 3, speed: 0, energy: 0, feed_lines: 50, paper_mode: null
    });

test('Start designing completes welcome without scanning, AI configuration or settings writes', async () => {
  const api = models();
  const mediaType = useStore.getState().settings.intended_media_type;
  await mount(OnboardingWizard);
  await click('Start designing');
  expect(useStore.getState()).toMatchObject({ onboardingComplete: true,
    selectedPrinter: null, showAiConfig: false });
  expect(useStore.getState().settings.intended_media_type).toBe(mediaType);
  expect(localStorage.getItem('catlabel_onboarding_completed_v1')).toBe('1');
  expect(api).not.toHaveBeenCalled();
});

test('models are searched across brands, and a selected offline profile is remembered', async () => {
  models();
  await mount(OnboardingWizard);
  await click('not here');
  const dialogs = () => [...document.querySelectorAll('[role=dialog]')];
  const input = document.querySelector('input[type=search]');
  const type = text => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, text);
    return act(() => input.dispatchEvent(new Event('input', { bubbles: true })));
  };
  const escape = () => act(() => input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })));
  await type('v5g 48.8');
  expect(dialogs()[1].textContent).toContain('48.8 mm');
  expect(dialogs()[1].textContent).toContain('PD01');
  expect(dialogs()[1].textContent).not.toContain('Unwanted');
  await escape();
  expect(input.value).toBe('');
  expect(dialogs()).toHaveLength(2);
  await escape();
  expect(dialogs()).toHaveLength(1);
  expect(useStore.getState().onboardingComplete).toBe(false);
  await click('not here');
  await click('PD01');
  expect(useStore.getState()).toMatchObject({ selectedPrinter: 'manual-pd01_v5g',
    selectedPrinterInfo: { transport: 'offline', dpi: 200, protocol_family: 'v5g' } });
  await act(() => useStore.setState({ selectedPrinter: null, selectedPrinterInfo: null }));
  await act(() => useStore.getState().restorePrinterChoice());
  expect(useStore.getState().selectedPrinter).toBe('manual-pd01_v5g');
  await useStore.getState().printPages([0]);
  expect(useStore.getState()).toMatchObject({ isPreparingForPrint: false, pendingPrintJob: null });
  expect(useStore.getState().printProblem.message).toContain('a model to design for');
});

test('the print panel waits for an explicit scan and discovery preserves the selected offline profile', async () => {
  const offline = { ...pd01, transport: 'offline', address: 'manual-pd01_v5g' };
  useStore.setState({ selectedPrinter: offline.address, selectedPrinterInfo: offline, manualPrinters: [offline] });
  const { api } = server({ scan: { devices: [{ ...pd01, ...device }] } });
  await mount(PrinterChooser);
  expect(api).not.toHaveBeenCalled();
  await click('Find printers');
  expect(api).toHaveBeenCalledTimes(1);
  expect(useStore.getState().selectedPrinter).toBe(offline.address);
  expect(container.textContent).toContain('Found one printer.');
  expect([...container.querySelectorAll('li button[aria-current]')].map(item => item.textContent)).toEqual([expect.stringContaining('PD01')]);
});

test('a failure during setup is told in the welcome window, which covers the editor', async () => {
  server();
  await mount(OnboardingWizard);
  await act(() => useStore.setState({ apiError: 'The settings of this printer could not be read.' }));
  const dialog = document.querySelector('[role=dialog]');
  expect(dialog.querySelector('[role=alert]').textContent).toContain('could not be read');
  await act(() => dialog.querySelector('[aria-label="Dismiss error"]').click());
  expect(dialog.querySelector('[role=alert]')).toBeNull();
});

test('the keyboard focus follows when the list of printers opens and closes', async () => {
  const printers = ['First', 'Second'].map((name, index) => ({ ...pd01, ...device, name, address: String(index) }));
  useStore.setState({ selectedPrinter: '0', selectedPrinterInfo: printers[0], printerScan: { ...useStore.getState().printerScan, devices: printers } });
  server();
  await mount(PrinterChooser);
  await click('Change printer');
  expect(document.activeElement.textContent).toContain('First');
  await click('Second');
  expect(useStore.getState().selectedPrinter).toBe('1');
  expect(document.activeElement).toBe(button('Change printer'));
});

test('a scan that finds nothing, or only part of it works, says so', async () => {
  server({ scan: { failures: ['Bluetooth adapter is powered off'] } });
  await mount(PrinterChooser);
  await click('Find printers');
  expect(container.textContent).toContain('No printers found. Switch the printer on');
  expect(container.textContent).toContain('Part of the scan failed:Bluetooth adapter is powered off');

  vi.spyOn(apiClient, 'apiJson').mockRejectedValue(new ApiRequestError('No adapter', { stage: 'scan' }));
  await click('Find printers');
  expect(container.textContent).toContain('The scan failed:No adapter');
  expect(container.textContent).not.toContain('No printers found');
  expect(button('Find printers').disabled).toBe(false);
});

test('a printer whose name several models share is chosen by its app and then remembered', async () => {
  const tiny = { ...pd01, name: 'Pocket Printer', model_id: 'pocket', apps: ['Tiny Print'], dpi: 203 };
  const toPrint = { ...pd01, name: 'P1', model_id: 'toprint_p1', apps: ['ToPrint'], dpi: 203 };
  const { sent } = server({
    models: [tiny, toPrint, pd01],
    scan: { unrecognized: [
      { ...device, name: 'P1', detection_status: 'ambiguous', detection_candidates: ['generic:pocket', 'generic:toprint_p1'] },
      { ...device, address: '2', name: 'Headphones', detection_status: 'unknown' }
    ] }
  });
  await mount(PrinterChooser);
  await click('Find printers');
  await click('P1: choose its model');
  const dialog = document.querySelector('[role=dialog]');
  expect(dialog.textContent).toContain('Several printers call themselves “P1”');
  expect([...dialog.querySelectorAll('section')][0].textContent).toBe(
    'Models with this namePocket PrinterTiny Print app · 48.8 mm · continuous roll203 dpiP1ToPrint app · 48.8 mm · continuous roll203 dpi');
  await click('ToPrint app');
  expect(sent).toEqual([[`/api/printers/${device.address}/profile`, { chosen_model: 'generic:toprint_p1' }]]);
  expect(document.querySelector('[role=dialog]')).toBeNull();
  const chosen = { name: 'P1', model_name: 'P1', model_id: 'toprint_p1', address: device.address, transport: 'ble', detection_status: 'chosen' };
  expect(useStore.getState()).toMatchObject({
    selectedPrinter: device.address, selectedPrinterInfo: chosen,
    printerScan: { devices: [chosen], unrecognized: [{ name: 'Headphones' }] }
  });

  // After a restart, the facts of the model come from the server's list again.
  useStore.setState({ selectedPrinter: null, selectedPrinterInfo: null, printerModels: { status: 'ready', models: [{ ...toPrint, width_px: 400 }] } });
  await act(() => useStore.getState().restorePrinterChoice());
  expect(useStore.getState()).toMatchObject({ selectedPrinter: device.address, selectedPrinterInfo: { ...chosen, width_px: 400 } });
});

test('a device of an unknown name can be made a printer, and a refusal keeps the window open', async () => {
  const put = vi.fn().mockRejectedValueOnce(new ApiRequestError('Disk is full', {})).mockResolvedValue(saved);
  server({ models: [pd01], put, scan: { unrecognized: [{ ...device, name: 'MP-58', detection_status: 'unknown' }] } });
  await mount(PrinterChooser);
  await click('Find printers');
  await click('Is your printer not listed?');
  await click('MP-58');
  await click('PD01');
  expect(document.querySelector('[role=dialog]').textContent).toContain('Disk is full');
  expect(useStore.getState().selectedPrinter).toBeNull();
  await click('PD01');
  expect(useStore.getState().selectedPrinterInfo).toMatchObject({ name: 'MP-58', model_id: 'pd01_v5g' });
});

test('choosing another model sends the old settings first and then forgets them', async () => {
  const printer = { ...pd01, ...device, detection_status: 'recognized', detection_candidates: ['generic:other'] };
  const other = { ...pd01, name: 'Other', model_id: 'other' };
  const { sent } = server({ models: [pd01, other] });
  const edited = { speed: 0, energy: 0, feed_lines: 70, paper_mode: null };
  useStore.setState({ selectedPrinter: device.address, selectedPrinterInfo: printer, printerProfile: edited, savedPrinterProfile: { ...edited, feed_lines: 50 } });
  await act(() => useStore.getState().choosePrinterModel(printer, other));
  expect(sent.map(([, body]) => body)).toEqual([{ feed_lines: 70 }, { chosen_model: 'generic:other' }]);
  expect(useStore.getState().selectedPrinterInfo.detection_candidates).toEqual(['generic:pd01_v5g', 'generic:other']);
});

test('choosing the same model again does not hide that its settings could not be saved', async () => {
  const printer = { ...pd01, ...device, detection_status: 'recognized' };
  server({ models: [pd01], put: async () => { throw new ApiRequestError('Disk is full', {}); } });
  const edited = { speed: 0, energy: 0, feed_lines: 70, paper_mode: null };
  useStore.setState({ selectedPrinter: device.address, selectedPrinterInfo: printer, printerProfile: edited, savedPrinterProfile: { ...edited, feed_lines: 50 } });
  await expect(useStore.getState().choosePrinterModel(printer, pd01)).rejects.toThrow('Disk is full');
  expect(useStore.getState().printerProfile.feed_lines).toBe(70);
});

test('a model chosen during a scan is not undone by its result', async () => {
  const other = { ...pd01, name: 'Other', model_id: 'other' };
  server();
  const answer = apiClient.apiJson.getMockImplementation();
  let finishScan;
  apiClient.apiJson.mockImplementation((url, init) => url.endsWith('/scan') ? new Promise(resolve => { finishScan = resolve; }) : answer(url, init));
  const scan = useStore.getState().scanPrinters();
  await useStore.getState().choosePrinterModel({ ...pd01, ...device }, other);
  finishScan({ devices: [{ ...pd01, ...device }, { ...pd01, ...device, address: '2' }], unrecognized: [], failures: [] });
  await scan;
  expect(useStore.getState().printerScan.devices.map(item => [item.address, item.model_id])).toEqual([['2', 'pd01_v5g'], [device.address, 'other']]);
});

test('the last printer comes back as the model that the server has for it', async () => {
  const other = { ...pd01, name: 'Other', model_id: 'other', dpi: 300 };
  localStorage.setItem('catlabel_last_printer_v1', JSON.stringify({ ...pd01, ...device }));
  server({ models: [pd01, other], profile: { ...saved, chosen_model: 'generic:other' } });
  await useStore.getState().restorePrinterChoice();
  expect(useStore.getState()).toMatchObject({ currentDpi: 300, selectedPrinterInfo: { name: 'PD01', model_id: 'other', address: device.address } });
});

test('two devices of one name can be told apart before a model is chosen', async () => {
  const unnamed = { ...device, name: 'P1', detection_status: 'ambiguous', detection_candidates: ['generic:pd01_v5g'] };
  server({ scan: { unrecognized: [unnamed, { ...unnamed, address: '2', display_address: 'AA:BB:CC:DD:EE:02' }] } });
  await mount(PrinterChooser);
  await click('Find printers');
  expect(button('LE EE:01: choose its model')).toBeTruthy();
  expect(button('LE EE:02: choose its model')).toBeTruthy();
});

test('choosing a physical printer replaces a remembered offline profile', async () => {
  server();
  const { setSelectedPrinter } = useStore.getState();
  await setSelectedPrinter('manual-pd01_v5g', { ...pd01, transport: 'offline', address: 'manual-pd01_v5g' });
  await setSelectedPrinter(device.address, { ...pd01, ...device });
  expect(Object.keys(localStorage)).toEqual(['catlabel_last_printer_v1']);
  await setSelectedPrinter('', null);
  expect(Object.keys(localStorage)).toEqual([]);
});

test('a model list that cannot be loaded says so, and can be loaded again', async () => {
  const api = vi.spyOn(apiClient, 'apiJson').mockRejectedValueOnce(new ApiRequestError('The list of printer models is malformed.', { stage: 'response_validation' }));
  await mount(OnboardingWizard);
  await click('not here');
  expect(document.querySelector('[role=alert]').textContent).toContain('The list of printer models is malformed');
  api.mockResolvedValue({ models: [pd01] });
  await click('Try again');
  await click('PD01');
  await click('Start designing');
  expect(useStore.getState().onboardingComplete).toBe(true);
});

test('a scan that began in setup goes on after closing it', async () => {
  let answer;
  vi.spyOn(apiClient, 'apiJson').mockReturnValue(new Promise(resolve => { answer = resolve; }));
  await mount(OnboardingWizard);
  await click('Find printers');
  await act(() => root.render(<PrinterChooser />));
  expect(button('Looking for printers').disabled).toBe(true);
  await act(async () => answer({ devices: [{ ...pd01, ...device }], unrecognized: [], failures: [] }));
  expect(container.textContent).toContain('Found one printer.');
});
