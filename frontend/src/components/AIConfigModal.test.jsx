import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import AIConfigModal from './AIConfigModal';

const api = vi.hoisted(() => ({ json: vi.fn() }));
vi.mock('../utils/apiClient', async importOriginal => ({ ...await importOriginal(), apiJson: api.json }));

const model = { id: 1, name: 'Qwen', model_name: 'qwen', vision_capable: false, reasoning_effort: '', is_active: true };
const provider = { id: 3, name: 'Local', provider: 'custom', base_url: 'http://localhost:1234/v1', use_env: false, vertex_region: '', has_api_key: true, models: [model] };
let root, container, onClose, onSave;
const button = name => [...document.querySelectorAll('button')].find(element => (element.getAttribute('aria-label') || element.textContent.trim()) === name);
const click = async name => { await act(async () => button(name).click()); };
const type = (label, value) => act(async () => {
  const input = [...document.querySelectorAll('label')].find(element => element.textContent.startsWith(label)).control;
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, value);
  input.dispatchEvent(new Event('input', { bubbles: true }));
});

beforeEach(async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  onClose = vi.fn(); onSave = vi.fn(async body => ({ status: 'ok', id: body.id ?? 9 }));
  api.json.mockImplementation(async (url, init) => init?.method === 'POST' ? onSave(JSON.parse(init.body)) : [provider]);
  container = document.createElement('div'); document.body.append(container); root = createRoot(container);
  await act(async () => root.render(<AIConfigModal onClose={onClose} />));
});
afterEach(async () => { await act(() => root.unmount()); container.remove(); });

test('trying again after a failure does not add a new provider twice', async () => {
  await click('Add provider'); await type('Provider alias', 'First');
  await click('Add provider'); await type('Provider alias', 'Second');
  vi.spyOn(console, 'error').mockImplementation(() => {});
  onSave.mockImplementation(async body => {
    if (body.name === 'Second') throw new Error('Enter a key');
    return { status: 'ok', id: body.id ?? 9 };
  });
  await click('Save AI settings');
  expect(document.querySelector('[role="alert"]').textContent).toBe('Enter a key');
  expect(onClose).not.toHaveBeenCalled();
  onSave.mockClear().mockImplementation(async body => ({ status: 'ok', id: body.id ?? 10 }));
  await click('Save AI settings');
  expect(onSave.mock.calls.map(([body]) => [body.name, body.id])).toEqual([['Local', 3], ['First', 9], ['Second', undefined]]);
  expect(onClose).toHaveBeenCalledOnce();
});

test('closing asks only if something would be lost', async () => {
  await type('Provider alias', 'Renamed');
  await click('Close AI settings');
  expect(onClose).not.toHaveBeenCalled();
  await click('Keep editing');
  await type('Provider alias', 'Local');
  await click('Close AI settings');
  expect(onClose).toHaveBeenCalledOnce();
});

test('a new address asks for the key again, because the old one is not sent there', async () => {
  const status = () => document.getElementById('provider-secret-status').textContent;
  expect(status()).toContain('Credentials are saved');
  await type('Base URL', 'https://example.invalid/v1');
  expect(status()).toContain('Enter the key again');
  await type('API key', 'new');
  expect(status()).not.toContain('Enter the key again');
});

test('nothing can be typed while saving, because it would be lost', async () => {
  let finish;
  onSave.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const address = document.querySelector('input[type=url]');
  expect(address.matches(':disabled')).toBe(false);
  await click('Save AI settings');
  expect(address.matches(':disabled')).toBe(true);
  await act(async () => finish({ id: 3 }));
  expect(onClose).toHaveBeenCalledOnce();
});
