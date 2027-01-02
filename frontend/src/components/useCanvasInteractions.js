import { useRef, useState, useEffect, useCallback } from 'react';
import { useStore } from '../store';
import { WORKSPACE_PAD, boundsOf, itemBounds, overlaps } from '../domain/geometry';
import { normalizePageIndex } from '../utils/canvasPages';
import { IS_MAC } from '../utils/canvasShortcuts';

const SNAP_PX = 6;
const FAR = 9999;

// On a Mac, Control with a click is a right click.
const isAdding = ({ shiftKey, ctrlKey, metaKey }) => shiftKey || metaKey || (ctrlKey && !IS_MAC);

/** Follow the pointer until it is released, also beyond the element that it was pressed on. */
export const followPointer = (onMove, onEnd) => {
  const controller = new AbortController();
  const end = event => { controller.abort(); onEnd?.(event); };
  window.addEventListener('pointermove', onMove, { signal: controller.signal });
  for (const type of ['pointerup', 'pointercancel']) window.addEventListener(type, end, { signal: controller.signal });
};

/** Find the nearest line that an edge or the middle can reach. */
const snap = (start, size, reach, label, others) => {
  const middle = start + size / 2;
  const lines = [
    ...[0, label].flatMap(at => [start, start + size].map(edge => ({ at, shift: at - edge, isLabel: true }))),
    { at: label / 2, shift: label / 2 - middle, isLabel: true },
    ...others.flatMap(other => [other.start, other.start + other.size])
      .flatMap(at => [start, start + size].map(edge => ({ at, shift: at - edge })))
  ].filter(({ shift }) => Math.abs(shift) <= reach);
  return lines.reduce((best, line) => (!best || Math.abs(line.shift) < Math.abs(best.shift) ? line : best), null);
};

export default function useCanvasInteractions({ items, selectedIds, currentPage, canvasWidth, canvasHeight, zoomScale, isPanning, updateItem, moveSelectedItems, setCurrentPage, selectItem, selectItems }) {
  const [snapLines, setSnapLines] = useState([]);
  const [selectionBox, setSelectionBox] = useState(null);
  const [menu, setMenu] = useState(null);
  const trRef = useRef(null);
  // Konva drags every selected element, and reports each of them. The pressed one leads.
  const leader = useRef(null);
  useEffect(() => {
    if (!trRef.current) return;
    const stage = trRef.current.getStage();
    if (!stage) return;

    const selectedNodes = selectedIds.map((id) => stage.findOne(`#node-${id}`)).filter(Boolean);
    trRef.current.nodes(selectedNodes);
    trRef.current.getLayer()?.batchDraw();
  }, [selectedIds, currentPage, items, isPanning]);

  const handleDragStart = useCallback((event, item) => {
    if (!leader.current?.node.isDragging()) leader.current = { id: item.id, node: event.target, dx: 0, dy: 0 };
  }, []);

  const handleDragMove = useCallback((event, item) => {
    const node = event.target;
    if (!leader.current) return;
    if (leader.current.id !== item.id) {
      node.position({ x: item.x + leader.current.dx, y: item.y + leader.current.dy });
      return;
    }
    const isMoving = ({ id }) => id === item.id || (selectedIds.includes(item.id) && selectedIds.includes(id));
    const onPage = items.filter(({ pageIndex }) => normalizePageIndex(pageIndex) === currentPage);
    let dx = node.x() - item.x;
    let dy = node.y() - item.y;
    const lines = [];
    if (!event.evt?.altKey) {
      const box = boundsOf(onPage.filter(isMoving));
      const others = onPage.filter(other => !isMoving(other)).map(itemBounds);
      const reach = SNAP_PX / zoomScale;
      const x = snap(box.x + dx, box.width, reach, canvasWidth, others.map(other => ({ start: other.x, size: other.width })));
      const y = snap(box.y + dy, box.height, reach, canvasHeight, others.map(other => ({ start: other.y, size: other.height })));
      if (x) { dx += x.shift; lines.push({ points: [x.at, -FAR, x.at, FAR], stroke: x.isLabel ? '#06b6d4' : '#f59e0b' }); }
      if (y) { dy += y.shift; lines.push({ points: [-FAR, y.at, FAR, y.at], stroke: y.isLabel ? '#ec4899' : '#f59e0b' }); }
    }
    node.position({ x: item.x + dx, y: item.y + dy });
    Object.assign(leader.current, { dx, dy });
    setSnapLines(previous => (previous.length || lines.length ? lines : previous));
  }, [canvasHeight, canvasWidth, currentPage, items, selectedIds, zoomScale]);

  const handleDragEnd = useCallback((event, item) => {
    if (leader.current?.id !== item.id) return;
    const { dx, dy } = leader.current;
    leader.current = null;
    setSnapLines([]);
    if (!dx && !dy) return;
    if (selectedIds.includes(item.id)) moveSelectedItems(dx, dy);
    else updateItem(item.id, { x: item.x + dx, y: item.y + dy });
  }, [moveSelectedItems, selectedIds, updateItem]);

  const handleItemPointerDown = useCallback((event, item) => {
    if (isPanning || event.evt.button === 1) return;
    event.cancelBubble = true;
    setCurrentPage(normalizePageIndex(item.pageIndex));
    useStore.getState().showElementSettings();
    // A press on one of several selected elements may start dragging them all.
    if (isAdding(event.evt) || !selectedIds.includes(item.id)) selectItem(item.id, isAdding(event.evt));
  }, [isPanning, selectItem, selectedIds, setCurrentPage]);

  const handleItemClick = useCallback((event, item) => {
    event.cancelBubble = true;
    // The right button opens the menu of everything that is selected.
    if (!isPanning && !isAdding(event.evt) && !(event.evt.button > 0)) selectItem(item.id);
  }, [isPanning, selectItem]);

  /** Draw a box from an empty spot and select what it touches. Touch scrolls the page instead. */
  const handleEmptyPointerDown = useCallback((event, pageIndex) => {
    const { evt } = event;
    if (isPanning || evt.button > 0 || evt.pointerType === 'touch') return;
    const stage = event.target.getStage();
    const position = pointer => {
      stage.setPointersPositions(pointer);
      const { x, y } = stage.getPointerPosition();
      return { x: x / zoomScale - WORKSPACE_PAD, y: y / zoomScale - WORKSPACE_PAD };
    };
    const start = position(evt);
    const adds = isAdding(evt);
    let box = null;
    setCurrentPage(pageIndex);
    if (!adds) selectItem(null);
    followPointer(pointer => {
      const end = position(pointer);
      box = { x: Math.min(start.x, end.x), y: Math.min(start.y, end.y), width: Math.abs(end.x - start.x), height: Math.abs(end.y - start.y) };
      setSelectionBox(box);
    }, ({ type }) => {
      setSelectionBox(null);
      if (type !== 'pointerup' || !box || box.width < 3 || box.height < 3) return;
      useStore.getState().showElementSettings();
      selectItems(useStore.getState().items
        .filter(item => normalizePageIndex(item.pageIndex) === pageIndex && overlaps(itemBounds(item), box))
        .map(({ id }) => id), adds);
    });
  }, [isPanning, selectItem, selectItems, setCurrentPage, zoomScale]);

  const handleEmptyClick = useCallback(event => {
    if (!isPanning && event.evt.pointerType === 'touch') selectItem(null);
  }, [isPanning, selectItem]);

  const handleContextMenu = useCallback((event, pageIndex) => {
    event.evt.preventDefault();
    const { selectItem: select, selectedIds: selected } = useStore.getState();
    const node = event.target.findAncestor(({ attrs }) => attrs.id?.startsWith('node-'), true);
    const id = node?.id().slice('node-'.length);
    setCurrentPage(pageIndex);
    if (!id) select(null);
    else if (!selected.includes(id)) select(id);
    setMenu({ x: event.evt.clientX, y: event.evt.clientY });
  }, [setCurrentPage]);
  const closeMenu = useCallback(() => setMenu(null), []);

  return {
    menu, closeMenu, handleContextMenu,
    trRef, snapLines, selectionBox, handleDragStart, handleDragMove, handleDragEnd,
    handleItemPointerDown, handleItemClick, handleEmptyPointerDown, handleEmptyClick
  };
}
