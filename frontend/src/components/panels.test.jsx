import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { useStore } from '../store';
import BatchDataPanel from './BatchDataPanel';
import DateToolModal from './DateToolModal';

let root, container;
const original = useStore.getState();
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  useStore.setState({ ...original, items: [{ id: 'text', type: 'text', text: '{{ id }} {{ owner }}' }], pageLayouts: [], batchRecords: [{ id: '', owner: 'Ann' }] }, true);
  container = document.createElement('div'); document.body.append(container); root = createRoot(container);
});
afterEach(async () => { await act(() => root.unmount()); container.remove(); useStore.setState(original, true); });

const button = text => [...document.querySelectorAll('button')].find(element => element.textContent.trim() === text);
const press = text => act(() => button(text).click());
const change = async (field, value) => {
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(field), 'value').set.call(field, value);
  await act(() => field.dispatchEvent(new Event(field.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true })));
};

test('numbers keep the other columns, and combinations wait for a value', async () => {
  await act(() => root.render(<BatchDataPanel />));
  await press('Combinations');
  expect(button('Create rows').disabled).toBe(true);
  await change(container.querySelector('form input'), ' , ');
  expect(button('Create rows').disabled).toBe(true);
  await press('Numbers');
  expect(button('Create numbers').disabled).toBe(true);
  await change(container.querySelector('select'), 'id');
  await change([...container.querySelectorAll('input[type=number]')][1], '2');
  await press('Create numbers');
  expect(useStore.getState().batchRecords).toEqual([{ id: '001', owner: 'Ann' }, { id: '002', owner: 'Ann' }]);
  expect([...container.querySelectorAll('tbody input')].map(input => input.value)).toEqual(['001', 'Ann', '002', 'Ann']);
});

test('typing in one row of data leaves the others alone', async () => {
  const other = { id: '2', owner: 'Bo' };
  useStore.setState({ batchRecords: [{ id: '1', owner: 'Ann' }, other] });
  await act(() => root.render(<BatchDataPanel />));
  await change(container.querySelector('[aria-label="Row 1, owner"]'), 'Anna');
  expect(useStore.getState().batchRecords).toEqual([{ id: '1', owner: 'Anna' }, other]);
  expect(useStore.getState().batchRecords[1]).toBe(other);
});

test('a date cannot be added while it is not one', async () => {
  const onClose = vi.fn();
  useStore.setState({ items: [] });
  await act(() => root.render(<DateToolModal onClose={onClose} />));
  await press('Days ahead');
  const days = document.querySelector('input[type=number]');
  await change(days, '');
  expect(button('Add to label').disabled).toBe(true);
  expect(document.body.textContent).toContain('Enter a whole number of days.');
  await press('Choose');
  expect(button('Add to label').disabled).toBe(true);
  await change(document.querySelector('input[type=date]'), '2027-03-01');
  await press('Add to label');
  expect(useStore.getState().items).toMatchObject([{ text: '2027-03-01' }]);
  expect(onClose).toHaveBeenCalled();
});
