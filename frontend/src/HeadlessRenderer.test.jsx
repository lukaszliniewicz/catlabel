import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import HeadlessRenderer from './HeadlessRenderer';
import { useStore } from './store';

const page = vi.hoisted(() => ({ current: null }));
vi.mock('./components/HeadlessPage', () => ({ default: (props) => { page.current = props; return null; } }));

let root;
const original = useStore.getState();
const design = { width: 384, height: 384, items: [], pageLayouts: [{ pageIndex: 0 }, { pageIndex: 2 }] };
const records = [{ name: 'Ada' }, { name: 'Bo' }];

const start = async (fontsLoaded = true) => {
  useStore.setState({ fetchFonts: async () => fontsLoaded, fetchSettings: async () => true });
  await act(() => root.render(<HeadlessRenderer />));
  window.__CATLABEL_RENDERER__.open({ canvas_state: design, variables_collection: records });
};
const draw = async (index) => {
  let answer;
  await act(async () => { answer = window.__CATLABEL_RENDERER__.draw(index); });
  return answer;
};

beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  page.current = null;
  root = createRoot(document.createElement('div'));
});
afterEach(async () => {
  await act(() => root.unmount());
  useStore.setState(original, true);
});

test('labels are drawn when they are asked for, page by page and row by row', async () => {
  await start();
  expect(page.current).toBeNull();
  for (const [index, name, pageIndex] of [[0, 'Ada', 0], [1, 'Ada', 2], [2, 'Bo', 0], [3, 'Bo', 2]]) {
    const answer = draw(index);
    await vi.waitFor(() => expect(page.current).toMatchObject({ record: { name }, pageIndex }));
    await act(() => page.current.onReady(`label ${index}`));
    expect(await answer).toEqual({ image: `label ${index}` });
  }
});

test('a label beyond the last one is refused', async () => {
  await start();
  expect(await draw(4)).toEqual({ error: 'The design has no label 5.' });
  expect(page.current).toBeNull();
});

test('a failure names its row, and fonts that are missing are reported', async () => {
  await start();
  const answer = draw(3);
  await vi.waitFor(() => expect(page.current).not.toBeNull());
  await act(() => page.current.onError(new Error('no picture')));
  expect(await answer).toEqual({ error: 'Row 2, label 3: no picture' });

  await act(() => root.unmount());
  expect(window.__CATLABEL_RENDERER__).toBeUndefined();
  root = createRoot(document.createElement('div'));
  await start(false);
  expect(await draw(0)).toEqual({ error: 'The fonts for the label could not be loaded.' });
});
