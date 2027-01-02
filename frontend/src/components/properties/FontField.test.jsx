import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import FontField from './FontField';
import { useStore } from '../../store';
import * as apiClient from '../../utils/apiClient';

let root, container;
const original = useStore.getState();
beforeEach(() => { globalThis.IS_REACT_ACT_ENVIRONMENT = true; container = document.createElement('div'); document.body.append(container); root = createRoot(container); });
afterEach(async () => { await act(() => root.unmount()); container.remove(); useStore.setState(original, true); vi.restoreAllMocks(); });

const upload = async () => {
  const input = container.querySelector('input[type=file]');
  Object.defineProperty(input, 'files', { value: [new File(['font'], 'Lobster-Regular.ttf')], configurable: true });
  await act(() => input.dispatchEvent(new Event('change', { bubbles: true })));
};

test('an uploaded font is chosen at once and confirmed', async () => {
  const choose = vi.fn();
  const api = vi.spyOn(apiClient, 'apiJson').mockResolvedValueOnce({ id: 9, name: 'Lobster-Regular.ttf' }).mockResolvedValueOnce([{ id: 9, name: 'Lobster-Regular.ttf' }]);
  await act(() => root.render(<FontField label="Font family" name="font" value="Roboto.ttf" onChange={choose} />));
  await upload();
  expect(api.mock.calls.map(([path]) => path)).toEqual(['/api/fonts', '/api/fonts']);
  expect(choose).toHaveBeenCalledWith('Lobster-Regular.ttf');
  expect(container.querySelector('[role=status]').textContent).toBe('Lobster-Regular uploaded and chosen.');
});

test('a font that could not be uploaded changes nothing', async () => {
  const choose = vi.fn();
  vi.spyOn(console, 'error').mockImplementation(() => {});
  vi.spyOn(apiClient, 'apiJson').mockRejectedValue(new Error('Not a font.'));
  await act(() => root.render(<FontField label="Font family" name="font" value="Roboto.ttf" onChange={choose} />));
  await upload();
  expect(choose).not.toHaveBeenCalled();
  expect(container.querySelector('[role=status]').textContent).toBe('');
  expect(useStore.getState().apiError).toContain('Not a font.');
});
