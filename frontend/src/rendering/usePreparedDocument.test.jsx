import React, { act, useEffect } from 'react';
import { createRoot } from 'react-dom/client';
import { expect, test, vi } from 'vitest';
import { useStore } from '../store';
import { prepareRenderFonts } from './readiness';
import { usePreparedDocument } from './usePreparedDocument';

vi.mock('./readiness', () => ({ prepareRenderFonts: vi.fn(async () => {}) }));

const records = [{}];
const fail = vi.fn();
const show = vi.fn();
const Design = ({ state }) => {
  const prepared = usePreparedDocument(state, records, fail);
  useEffect(() => show(prepared));
  return null;
};
const shown = () => show.mock.lastCall[0];

test('a design is ready only for the default font it was measured with', async () => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  const root = createRoot(document.createElement('div'));
  const state = { width: 384, height: 200, activeTemplate: { id: 'title_subtitle', params: { title: 'Tea' } } };
  await act(() => root.render(<Design state={state} />));
  expect(shown().pageLayouts, 'older designs have their template beside the pages').toHaveLength(1);
  expect(shown().pageLayouts[0].htmlContent).toContain('Tea');

  let fontsAreReady;
  prepareRenderFonts.mockReturnValueOnce(new Promise(resolve => { fontsAreReady = resolve; }));
  await act(() => useStore.setState({ settings: { ...useStore.getState().settings, default_font: 'Other.ttf' } }));
  expect(shown()).toBeNull();
  await act(async () => fontsAreReady());
  expect(shown()).not.toBeNull();
  await act(() => root.unmount());
  expect(fail).not.toHaveBeenCalled();
});
