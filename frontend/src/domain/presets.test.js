import { expect, test } from 'vitest';
import { useStore } from '../store';
import { presetTitle } from './presets';

test('a size is not repeated in the name beside it', () => {
  expect(presetTitle({ name: 'Pre-cut: Niimbot 40x12mm' })).toBe('Pre-cut: Niimbot');
  expect(presetTitle({ name: 'Phomemo D-Series (12x40mm)' })).toBe('Phomemo D-Series');
  expect(presetTitle({ name: 'Jam jars' })).toBe('Jam jars');
  expect(presetTitle({ name: '40 × 12 mm' })).toBe('40 × 12 mm');
});

test('of several presets with one size, the chosen one is named', () => {
  const original = useStore.getState();
  const size = { width_mm: 40, height_mm: 12, is_rotated: true };
  const labelPresets = [{ id: 1, name: 'Phomemo', ...size }, { id: 2, name: 'Niimbot', ...size }];
  useStore.setState({ labelPresets, selectedPrinterInfo: { vendor: 'phomemo' } });
  const { applyPreset, getActivePreset } = useStore.getState();
  applyPreset(labelPresets[1]);
  expect(getActivePreset().name).toBe('Niimbot');
  applyPreset({ width_mm: 40, height_mm: 12, is_rotated: true });
  expect(getActivePreset().name).toBe('Phomemo');
  useStore.setState(original, true);
});
