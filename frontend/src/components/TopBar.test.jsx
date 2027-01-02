import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { expect, test } from 'vitest';
import { useStore } from '../store';
import TopBar from './TopBar';

test('a dialog opened from the bar survives a change of the window size', async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  const original = useStore.getState();
  const container = document.createElement('div'); document.body.append(container);
  const root = createRoot(container);
  useStore.setState({ layout: 'small', currentProjectId: null });
  await act(() => root.render(<TopBar onOpenHarness={() => {}} />));
  await act(() => [...container.querySelectorAll('button')].find(({ textContent }) => textContent === 'Save').click());
  const name = document.querySelector('[role=dialog] input');
  await act(() => useStore.getState().setLayout('medium'));
  expect(name.isConnected).toBe(true);
  await act(() => root.unmount()); container.remove(); useStore.setState(original, true);
});
