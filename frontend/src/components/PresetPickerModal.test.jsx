import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import PresetPickerModal from './PresetPickerModal';
import SavePresetModal from './SavePresetModal';
import { useStore } from '../store';

let root, container;
const original = useStore.getState();
beforeEach(() => { globalThis.IS_REACT_ACT_ENVIRONMENT = true; container = document.createElement('div'); document.body.append(container); root = createRoot(container); });
afterEach(async () => { await act(() => root.unmount()); container.remove(); useStore.setState(original, true); });
const button = name => [...document.querySelectorAll('button')].find(element => (element.getAttribute('aria-label') || element.textContent) === name);

test('only own presets can be deleted, after a question', async () => {
  const size = { width_mm: 40, height_mm: 20, media_type: 'any', is_rotated: false };
  const deletePreset = vi.fn(async () => { useStore.setState({ apiError: 'The server is away.' }); return false; });
  useStore.setState({ deletePreset, labelPresets: [{ ...size, id: 1, name: 'A6', built_in: true }, { ...size, id: 2, name: 'Spice jar', built_in: false }] });
  await act(() => root.render(<PresetPickerModal onClose={() => {}} />));
  expect(button('Delete A6')).toBeUndefined();
  await act(() => button('Delete Spice jar').click());
  expect(deletePreset).not.toHaveBeenCalled();
  await act(() => button('Delete preset').click());
  expect(deletePreset).toHaveBeenCalledWith(2);
  expect(document.querySelector('[role=alert]').textContent).toBe('The server is away.');
  deletePreset.mockResolvedValue(true);
  await act(() => button('Delete preset').click());
  expect(button('Delete preset')).toBeUndefined();
});

test('the dialog for a new preset keeps what was typed until it is saved', async () => {
  const onClose = vi.fn();
  const savePreset = vi.fn(async () => { useStore.setState({ apiError: 'There is already a preset with this name.' }); return false; });
  useStore.setState({ savePreset });
  await act(() => root.render(<SavePresetModal onClose={onClose} />));
  const name = document.querySelector('[role=dialog] input');
  await act(() => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(name, 'Jar'); name.dispatchEvent(new Event('input', { bubbles: true })); });
  await act(() => button('Save preset').click());
  expect(onClose).not.toHaveBeenCalled();
  expect(name.value).toBe('Jar');
  expect(document.querySelector('[role=alert]').textContent).toBe('There is already a preset with this name.');
  savePreset.mockResolvedValue(true);
  await act(() => button('Save preset').click());
  expect(onClose).toHaveBeenCalledOnce();
});
