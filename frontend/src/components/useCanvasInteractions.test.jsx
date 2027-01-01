import React, { act, useEffect, useImperativeHandle } from 'react';
import { createRoot } from 'react-dom/client';
import { beforeEach, afterEach, expect, test, vi } from 'vitest';
import useCanvasInteractions from './useCanvasInteractions';
import { useStore } from '../store';
let root, container, interactions;
const original = useStore.getState();
function TransformerStub({ ref, transformer }) {
  useImperativeHandle(ref, () => transformer, [transformer]);
  return null;
}
function Harness({ isPanning = false, zoomScale = 1, transformer }) {
  const state = useStore();
  const { trRef, ...current } = useCanvasInteractions({ ...state, isPanning, zoomScale });
  useEffect(() => { interactions = current; });
  return !isPanning && transformer && <TransformerStub ref={trRef} transformer={transformer} />;
}
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  useStore.setState({ ...original, canvasWidth: 400, canvasHeight: 400, currentPage: 0,
    items: [{ id: 'dragged', type: 'shape', x: 20, y: 60, width: 20, height: 20 },
      { id: 'legacy', type: 'shape', x: 40, y: 80, width: 50, height: 40 },
      { id: 'other-page', type: 'shape', pageIndex: 1, x: 45, y: 85, width: 50, height: 40 }], selectedId: null, selectedIds: [] }, true);
  container = document.createElement('div'); document.body.append(container); root = createRoot(container);
});
afterEach(async () => { await act(() => root.unmount()); container.remove(); useStore.setState(original, true); });
/** Stand in for a Konva node that the pointer drags. */
const draggedNode = (x, y) => {
  const place = { x, y };
  return { x: () => place.x, y: () => place.y, position: next => Object.assign(place, next), isDragging: () => true, place };
};
test('a dragged object snaps to the nearest line, and never to objects of other pages', async () => {
  await act(() => root.render(<Harness />));
  const item = useStore.getState().items[0];
  const target = draggedNode(43, 83);
  await act(() => interactions.handleDragStart({ target }, item));
  await act(() => interactions.handleDragMove({ target }, item));
  expect(target.place).toEqual({ x: 40, y: 80 });
  expect(interactions.snapLines).toHaveLength(2);
  target.position({ x: 43, y: 83 });
  await act(() => interactions.handleDragMove({ target, evt: { altKey: true } }, item));
  expect(target.place, 'Alt moves freely').toEqual({ x: 43, y: 83 });
  await act(() => interactions.handleDragEnd({ target }, item));
  expect(useStore.getState().items[0]).toMatchObject({ x: 43, y: 83 });
  expect(interactions.snapLines).toEqual([]);
});
test('snapping reaches less far when zoomed in', async () => {
  await act(() => root.render(<Harness zoomScale={3} />));
  const item = useStore.getState().items[0];
  const target = draggedNode(43, 200);
  await act(() => interactions.handleDragStart({ target }, item));
  await act(() => interactions.handleDragMove({ target }, item));
  expect(target.place.x).toBe(43);
});
test('pointer selection normalizes legacy pages and stays unchanged while panning', async () => {
  await act(() => root.render(<Harness />));
  const event = { evt: { shiftKey: true }, cancelBubble: false };
  await act(() => interactions.handleItemPointerDown(event, useStore.getState().items[1]));
  expect(event.cancelBubble).toBe(true); expect(useStore.getState().selectedIds).toEqual(['legacy']);
  await act(() => root.render(<Harness isPanning />));
  await act(() => interactions.handleItemPointerDown({ evt: {} }, useStore.getState().items[0]));
  expect(useStore.getState().selectedIds).toEqual(['legacy']);
});
test('ending pan reattaches selection to the replacement transformer without a document edit', async () => {
  useStore.setState({ selectedIds: ['legacy'] });
  const node = {}, nodes = vi.fn(), batchDraw = vi.fn();
  const transformer = { getStage: () => ({ findOne: () => node }), nodes, getLayer: () => ({ batchDraw }) };
  await act(() => root.render(<Harness transformer={transformer} />));
  expect(nodes).toHaveBeenCalledWith([node]); nodes.mockClear();
  await act(() => root.render(<Harness transformer={transformer} isPanning />));
  expect(nodes).not.toHaveBeenCalled();
  await act(() => root.render(<Harness transformer={transformer} />));
  expect(nodes).toHaveBeenCalledOnce(); expect(nodes).toHaveBeenCalledWith([node]);
});
