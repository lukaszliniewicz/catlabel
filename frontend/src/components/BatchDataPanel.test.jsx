import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, expect, test } from 'vitest';
import { useStore } from '../store';
import BatchDataPanel from './BatchDataPanel';

let root, container;
const original = useStore.getState();
beforeEach(() => { globalThis.IS_REACT_ACT_ENVIRONMENT = true; container = document.createElement('div'); document.body.append(container); root = createRoot(container); });
afterEach(async () => { await act(() => root.unmount()); container.remove(); useStore.setState(original, true); });
const click = name => act(() => [...container.querySelectorAll('button')].find(({ textContent }) => textContent === name).click());
const field = name => [...container.querySelectorAll('input')].find(({ labels }) => labels?.[0]?.textContent === name);
const type = (input, value) => act(() => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, value);
  input.dispatchEvent(new Event('input', { bubbles: true }));
});

test('what was typed stays while the table is shown, and a variable can have any name', async () => {
  useStore.setState({ items: [{ id: 'a', type: 'text', text: '{{ constructor }} {{ size }}' }], batchRecords: [{}] });
  await act(() => root.render(<BatchDataPanel />));
  expect([...container.querySelectorAll('tbody input')].map(({ value }) => value)).toEqual(['', '']);
  await click('Combinations');
  expect(field('constructor').value).toBe('');
  await type(field('size'), 'M2, M3');
  await click('Numbers'); await type(field('To'), '30');
  await click('Table'); await click('Numbers');
  expect(field('To').value).toBe('30');
  await click('Combinations');
  expect(field('size').value).toBe('M2, M3');
  await click('Create rows');
  expect(useStore.getState().batchRecords).toMatchObject([{ size: 'M2' }, { size: 'M3' }]);
});
