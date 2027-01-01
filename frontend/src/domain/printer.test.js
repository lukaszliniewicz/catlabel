import { expect, test } from 'vitest';

import {
  changedPrinterSettings,
  darknessName,
  isPrinterProfile,
  isPrinterScanResponse,
  isPrinterSupportedModelsResponse,
  printerLabel,
  shownDarkness,
} from './printer';

const unavailable = { available: false };

const niimbotModel = {
  name: 'D11/D110 (15mm)',
  vendor: 'niimbot',
  vendor_display: 'Niimbot',
  model_id: 'D110',
  width_px: 120,
  width_mm: 15,
  dpi: 203,
  media_type: 'pre-cut',
  protocol_family: 'niimbot',
  protocol_variant: 'd110',
  default_energy: 3,
  max_density: 5,
  capabilities: {
    speed: unavailable,
    energy: unavailable,
    density: { available: true, min: 1, max: 5, default: 3 },
    feed: unavailable,
  },
};

const genericModel = {
  name: 'Generic label printer',
  vendor: 'generic',
  vendor_display: 'Generic / Cat Printers',
  model: 'GENERIC-1',
  model_no: 'GENERIC-1',
  model_id: 'GENERIC-1',
  width_px: 384,
  width_mm: 48,
  dpi: 203,
  media_type: 'continuous',
  protocol_family: 'legacy',
  protocol_variant: null,
  default_speed: 0,
  default_energy: 5000,
  min_energy: 1,
  max_energy: 65535,
  max_speed: 100,
  max_density: null,
  min_density: null,
  default_density: null,
  supported_paper_modes: [{ value: 'plain', label: 'Plain' }],
  capabilities: {
    speed: { available: true, min: 0, max: 100, default: 0 },
    energy: { available: true, min: 1, max: 65535, step: 500, default: 5000 },
    density: unavailable,
    feed: { available: true, default: 50 },
  },
};

test('supported-model response accepts vendor-specific capability variation and extra metadata', () => {
  expect(isPrinterSupportedModelsResponse({
    models: [niimbotModel, genericModel],
    snapshot_version: 4,
  })).toBe(true);
});

test('hardware and model guards reject malformed consumed fields', () => {
  expect(isPrinterSupportedModelsResponse({ models: [{ ...genericModel, width_px: '384' }] })).toBe(false);
  expect(isPrinterSupportedModelsResponse({
    models: [{
      ...niimbotModel,
      capabilities: {
        ...niimbotModel.capabilities,
        density: { available: true, min: 1, max: 5, default: '3' },
      },
    }],
  })).toBe(false);
});

test('scan response accepts nullable pairing and classic or BLE transports', () => {
  const discovered = {
    ...niimbotModel,
    detection_status: 'recognized',
    address: 'AA:BB:CC:DD:EE:FF',
    display_address: 'AA:BB:CC:DD:EE:FF',
    paired: null,
    transport: 'ble',
  };

  const response = { devices: [discovered], unrecognized: [], failures: [] };
  expect(isPrinterScanResponse(response)).toBe(true);
  expect(isPrinterScanResponse({ ...response, devices: [{ ...discovered, transport: 'offline' }] })).toBe(false);
  expect(isPrinterScanResponse({ ...response, failures: [{ message: 'adapter' }] })).toBe(false);

  const { address, display_address, paired, transport } = discovered;
  const unknown = { name: 'P1', address, display_address, paired, transport, detection_status: 'ambiguous', detection_candidates: ['generic:a'] };
  expect(isPrinterScanResponse({ ...response, unrecognized: [unknown] })).toBe(true);
  expect(isPrinterScanResponse({ ...response, unrecognized: [{ ...unknown, name: null }] })).toBe(false);
});

test('two printers of one name are told apart', () => {
  const one = { name: 'GT01', display_address: 'AA:BB:CC:DD:EE:01', transport: 'ble' };
  const two = { name: 'GT01', display_address: 'AA:BB:CC:DD:EE:02', transport: 'classic' };
  expect(printerLabel(one, [one])).toBe('GT01');
  expect([one, two].map(item => printerLabel(item, [one, two]))).toEqual(['GT01 · LE EE:01', 'GT01 · Classic EE:02']);
});

test('printer profile preserves backend nullable settings', () => {
  expect(isPrinterProfile({
    id: 7,
    mac_address: 'AA:BB:CC:DD:EE:FF',
    name: null,
    transport: 'BLE',
    default_darkness: 3,
    speed: null,
    energy: null,
    feed_lines: null,
    paper_mode: null,
    server_metadata: { revision: 1 },
  })).toBe(true);

  expect(isPrinterProfile({
    id: 7,
    mac_address: 'AA:BB:CC:DD:EE:FF',
    name: null,
    transport: 'BLE',
    default_darkness: 3,
    speed: null,
    energy: null,
    feed_lines: '0',
    paper_mode: null,
  })).toBe(false);
});

test('only changed printer settings are listed and automatic ones become null', () => {
  const saved = { speed: 4, energy: 3, feed_lines: 50, paper_mode: 'label' };
  const changed = (edits, density) => changedPrinterSettings(saved, { ...saved, ...edits }, { density });
  expect(changed({})).toEqual({});
  expect(changed({ speed: 0, feed_lines: 0 })).toEqual({ speed: null, feed_lines: 0 });
  expect(changed({ paper_mode: null })).toEqual({ paper_mode: null });
  expect(changed({ energy: 0 }, { available: true, allow_auto: true })).toEqual({ energy: null });
  expect(changed({ energy: 0 }, { available: true, min: 0, allow_auto: false })).toEqual({ energy: 0 });
  expect(changed({ energy: 0 }, { available: false })).toEqual({ energy: null });
});

test('a saved darkness is shown when it fits the printer', () => {
  const levels = { available: true, min: 1, max: 5, default: 3, allow_auto: false, scale: 'level' };
  expect([null, 0, 1, 5].map(saved => shownDarkness(saved, levels))).toEqual([3, 3, 1, 5]);
  expect(shownDarkness(12000, levels), 'a heat saved by an older version').toBe(3);
  expect(shownDarkness(0, { ...levels, min: 0, max: 2, default: 1 }), 'zero is a real level here').toBe(0);
  expect([null, 0, 2].map(saved => shownDarkness(saved, { ...levels, default: null, allow_auto: true }))).toEqual([0, 0, 2]);
  expect(shownDarkness(250, { available: true, min: 1, max: 200, default: 130, allow_auto: true, scale: 'raw' })).toBe(200);
  expect(shownDarkness(5, { available: true, min: 1, max: 3, default: 2 }), 'a Niimbot D11 stops at 3').toBe(3);
});

test('darkness levels are named by their distance from the normal one', () => {
  const names = (min, max, normal) => Array.from({ length: max - min + 1 }, (_, i) => darknessName(min + i, { available: true, min, max, default: normal }));
  expect(names(1, 5, 3)).toEqual(['Lightest', 'Light', 'Normal', 'Dark', 'Darkest']);
  expect(names(0, 2, 1)).toEqual(['Light', 'Normal', 'Dark']);
  expect(names(1, 5, null)).toEqual(['Lightest', 'Light', 'Normal', 'Dark', 'Darkest']);
  expect(names(1, 8, 6)).toEqual(['Lightest', 'Light', 'Light', 'Light', 'Light', 'Normal', 'Dark', 'Darkest']);
});
