import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { beforeEach, afterEach, expect, test, vi } from 'vitest';
import { useStore } from '../store';
import * as apiClient from '../utils/apiClient';
import DocumentHeader from './DocumentHeader';

let root;
let container;
const original = useStore.getState();
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  localStorage.clear();
  useStore.setState(original, true);
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
});
afterEach(async () => {
  await act(() => root.unmount());
  container.remove();
  useStore.setState(original, true);
  vi.useRealTimers();
  vi.restoreAllMocks();
});
const mount = () => act(() => root.render(<DocumentHeader />));
const click = text => act(() => [...container.querySelectorAll('button')].find(button => button.textContent === text).click());

const press = key => act(() => {
  const event = new KeyboardEvent('keydown', { key, ctrlKey: true, bubbles: true, cancelable: true });
  document.body.dispatchEvent(event);
  expect(event.defaultPrevented).toBe(true);
});
const dialog = () => document.querySelector('[role=dialog]');
const submitName = async name => {
  const field = dialog().querySelector('input');
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(field, name);
  await act(() => field.dispatchEvent(new Event('input', { bubbles: true })));
  await act(() => dialog().requestSubmit());
};
const text = () => container.querySelector('header').textContent;

test('the first save asks for a name, later ones go straight to the project', async () => {
  useStore.setState({ fetchProjects: vi.fn() });
  const request = vi.spyOn(apiClient, 'apiFetch').mockImplementation(async url => Response.json({ id: 7, revision: url === '/api/projects' ? 1 : 2 }));
  useStore.getState().setItems([{ id: 'a', type: 'text' }]);
  await mount();
  expect(text()).toContain('Untitled designUnsaved changes');
  await press('s'); await submitName(' Jam ');
  expect(dialog()).toBeNull();
  expect(JSON.parse(request.mock.calls[0][1].body).name).toBe('Jam');
  expect(text()).toContain('JamSaved');
  expect(container.querySelector('button').disabled).toBe(true);
  await act(() => useStore.getState().setItems([{ id: 'b', type: 'text' }]));
  expect(text()).toContain('Unsaved changes');
  await press('s');
  expect(request.mock.calls[1][0]).toBe('/api/projects/7');
  expect(text()).toContain('JamSaved');
  expect(useStore.getState().currentProjectRevision).toBe(2);
});

test('a refused save keeps the name dialog open with the reason', async () => {
  vi.spyOn(apiClient, 'apiFetch').mockRejectedValue(new Error('This design cannot be saved. Too many pages.'));
  await mount(); await click('Save'); await submitName('Jam');
  expect(dialog().querySelector('[role=alert]').textContent).toContain('Too many pages.');
  expect(useStore.getState().currentProjectId).toBeNull();
  expect(useStore.getState().apiError).toBeFalsy();
  expect(text()).toContain('Not saved. Your edits are still here.');
});

test('the shortcut does nothing behind an open dialog', async () => {
  await mount(); await press('s'); await press('s');
  expect(document.querySelectorAll('[role=dialog]')).toHaveLength(1);
});
