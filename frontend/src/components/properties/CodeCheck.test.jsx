import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { expect, test, vi } from 'vitest';
import { useStore } from '../../store';
import CodeCheck from './CodeCheck';

vi.mock('../../rendering/codes', () => ({ codeProblem: async (type, value) => /^\d{12}$/.test(value) ? '' : 'It must have 12 digits.' }));

test('every row of a batch is checked, and the one that is wrong is named', async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  const container = document.createElement('div');
  const root = createRoot(container);
  const show = async (data, batchRecords) => {
    await act(async () => useStore.setState({ batchRecords }));
    await act(async () => root.render(<CodeCheck item={{ type: 'barcode', data }} />));
    await act(() => new Promise(resolve => { setTimeout(resolve, 20); }));
    return container.textContent;
  };
  const code = '123456789012';
  expect(await show('{{ code }}', [{ code }, { code: '590' }, { code }])).toBe('Row 2: It must have 12 digits.');
  expect(await show('{{ code }}', [{ code }])).toBe('');
  expect(await show('590', [{}])).toBe('It must have 12 digits.');
  await act(() => root.unmount());
});
