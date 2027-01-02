import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { useStore } from '../store';
import * as apiClient from '../utils/apiClient';
import DefaultsDialog from './DefaultsDialog';

let root, container, close;
const original = useStore.getState();
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  container = document.body.appendChild(document.createElement('div')); root = createRoot(container); close = vi.fn();
});
afterEach(async () => { await act(() => root.unmount()); container.remove(); vi.restoreAllMocks(); useStore.setState(original, true); });

test('defaults stay open with what was chosen if they could not be saved', async () => {
  const request = vi.spyOn(apiClient, 'apiFetch').mockRejectedValueOnce(new Error('The disk is full.')).mockResolvedValue({ status: 200 });
  await act(() => root.render(<DefaultsDialog onClose={close} />));
  const paper = document.querySelector('select[name=intended_media_type]');
  await act(() => { paper.value = 'both'; paper.dispatchEvent(new Event('change', { bubbles: true })); });
  const save = () => act(async () => document.querySelector('form').requestSubmit());
  await save();
  expect(document.querySelector('[role=alert]').textContent).toContain('The disk is full.');
  expect(paper.value).toBe('both');
  expect(close).not.toHaveBeenCalled();
  await save();
  expect(close).toHaveBeenCalledOnce();
  expect(JSON.parse(request.mock.lastCall[1].body)).toMatchObject({ intended_media_type: 'both', default_dpi: original.settings.default_dpi });
  expect(useStore.getState().settings.intended_media_type).toBe('both');
});
