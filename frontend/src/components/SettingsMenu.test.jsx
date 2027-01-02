import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { beforeEach, afterEach, expect, test, vi } from 'vitest';
import { useStore } from '../store';
import * as apiClient from '../utils/apiClient';
import { readPreferences } from '../utils/preferences';
import SettingsMenu from './SettingsMenu';

let root;
let quitStatus;
let container;
const original = useStore.getState();
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  localStorage.clear();
  quitStatus = { available: false, printing: false };
  vi.spyOn(apiClient, 'apiJson').mockImplementation(async (url, options) => options?.method === 'POST' ? { status: 'stopping' } : quitStatus);
  container = document.createElement('div'); document.body.append(container); root = createRoot(container);
});
afterEach(async () => { await act(() => root.unmount()); container.remove(); useStore.setState(original, true); vi.restoreAllMocks(); });
const click = text => act(() => [...container.querySelectorAll('button, label')].find(item => item.textContent === text).click());

test('appearance and dithering are remembered, and anything odd in storage is ignored', async () => {
  await act(() => root.render(<SettingsMenu onOpenHarness={() => {}} />));
  await click('Settings'); await click('Dark');
  await act(() => useStore.getState().setDither(false));
  expect(readPreferences()).toEqual({ theme: 'dark', dither: false, dockedPanel: 'add' });
  localStorage.setItem('catlabel_preferences_v1', '{"theme":"neon","dither":1}');
  expect(readPreferences()).toEqual({ theme: 'auto', dither: true, dockedPanel: 'add' });
  localStorage.setItem('catlabel_preferences_v1', 'broken');
  expect(readPreferences()).toEqual({ theme: 'auto', dither: true, dockedPanel: 'add' });
});

test('Escape in a dialog over the menu is for the dialog', async () => {
  const outer = vi.fn();
  const dialog = document.createElement('div');
  dialog.setAttribute('aria-modal', 'true'); document.body.append(dialog);
  await act(() => root.render(<SettingsMenu onOpenHarness={() => {}} />));
  await click('Settings');
  document.addEventListener('keydown', outer);
  await act(() => dialog.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })));
  document.removeEventListener('keydown', outer); dialog.remove();
  expect(outer).toHaveBeenCalledOnce();
  expect(container.querySelector('button').getAttribute('aria-expanded')).toBe('true');
});

test('closing a dialog of the menu goes back to Settings', async () => {
  await act(() => root.render(<SettingsMenu onOpenHarness={() => {}} />));
  await click('Settings');
  await act(() => [...container.querySelectorAll('button')].find(item => item.textContent === 'Defaults').focus());
  await click('Defaults');
  const cancel = [...document.querySelectorAll('[role=dialog] button')].find(item => item.textContent === 'Cancel');
  await act(() => cancel.click());
  expect(document.querySelector('[role=dialog]')).toBeNull();
  expect(document.activeElement.textContent).toBe('Settings');
});

test('Escape closes only the menu, and an entry closes it too', async () => {
  const outer = vi.fn();
  const openHarness = vi.fn();
  document.addEventListener('keydown', outer);
  await act(() => root.render(<SettingsMenu onOpenHarness={openHarness} />));
  await click('Settings');
  const menu = container.querySelector('button');
  await act(() => menu.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })));
  document.removeEventListener('keydown', outer);
  expect(menu.getAttribute('aria-expanded')).toBe('false');
  expect(document.activeElement).toBe(menu);
  expect(outer).not.toHaveBeenCalled();
  await click('Settings'); await click('Connect AI harness');
  expect(openHarness).toHaveBeenCalledOnce();
  expect(menu.getAttribute('aria-expanded')).toBe('false');
});

test('quitting promises no copy of a design that the browser could not keep', async () => {
  quitStatus = { available: true, printing: false };
  await act(() => useStore.setState({ items: [{ id: 'new', type: 'text', text: 'New' }], hasDraftFailed: true }));
  await act(() => root.render(<SettingsMenu onOpenHarness={() => {}} />));
  await click('Settings'); await click('Quit CatLabel');
  const dialog = document.querySelector('[role=dialog]');
  expect(dialog.textContent).toContain('this browser cannot keep a copy of them');
  expect(dialog.textContent).toContain('Quit without saving');
  await act(() => useStore.getState().setDraftFailed(false));
  expect(dialog.textContent).toContain('This browser keeps a copy');
  expect(dialog.textContent).not.toContain('Quit without saving');
});

test('CatLabel can be stopped only where it was started, and says what stops with it', async () => {
  const pressIn = (text) => act(() => [...document.body.querySelectorAll('[role=dialog] button')].find(item => item.textContent === text).click());
  await act(() => useStore.setState({ items: [{ id: 'new', type: 'text', text: 'New' }] }));
  await act(() => root.render(<SettingsMenu onOpenHarness={() => {}} />));
  await click('Settings');
  expect(container.textContent).not.toContain('Quit CatLabel');
  quitStatus = { available: true, printing: true };
  await click('Settings'); await click('Settings'); await click('Quit CatLabel');
  const dialog = document.querySelector('[role=dialog]');
  expect(dialog.textContent).toContain('A label is being printed.');
  expect(dialog.textContent).toContain('This browser keeps a copy');
  apiClient.apiJson.mockRejectedValueOnce(new Error('Not now'));
  await pressIn('Quit');
  expect(dialog.textContent).toContain('Not now');
  await pressIn('Quit');
  expect(document.querySelector('[role=dialog]')).toBeNull();
  expect(document.querySelector('[role=alert]').textContent).toContain('CatLabel is closed.');
});
