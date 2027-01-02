import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { expect, test, vi } from 'vitest';
import { renderCode } from './codes';
import { useCodeImage } from './useCanvasResources';

vi.mock('./codes', () => ({ renderCode: vi.fn() }));
vi.mock('./readiness', () => ({ loadRenderImage: async src => src }));
const Code = ({ value }) => { const { image, error } = useCodeImage('qrcode', value, '', 90, 90); return image || error?.message || 'Pending'; };

test('a late old code cannot replace the new one', async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  const container = document.createElement('div'), root = createRoot(container);
  let finishOld;
  renderCode.mockImplementation((_, value) => value === 'old' ? new Promise(resolve => { finishOld = resolve; }) : Promise.resolve(value));
  await act(() => root.render(<Code value="old" />)); expect(container.textContent).toBe('Pending');
  await act(() => root.render(<Code value="new" />)); expect(container.textContent).toBe('new');
  await act(() => finishOld('old')); expect(container.textContent).toBe('new');
  await act(() => root.render(<Code value="" />)); expect(container.textContent).toBe('A label code has no value.');
  await act(() => root.unmount());
});
