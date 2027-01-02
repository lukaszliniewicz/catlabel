import React, { useEffect, useLayoutEffect, useRef } from 'react';
import { useStore } from '../store';
import { useShallow } from 'zustand/react/shallow';
import CanvasMenu from './CanvasMenu';
import CanvasPagePreview from './CanvasPagePreview';
import useCanvasKeyboard from './useCanvasKeyboard';
import useCanvasInteractions, { followPointer } from './useCanvasInteractions';
import { WORKSPACE_PAD, boundsOf } from '../domain/geometry';
import { currentZoom } from '../domain/zoom';
import { isTurned, labelFit, printWidthPx } from '../domain/labelFit';
import { getPageIndices, getPageItems, getPageLayout } from '../utils/canvasPages';

// The name of a label and its buttons stand above it.
const PAGE_HEADER_PX = 52;

export default function CanvasArea() {
  const {
    items,
    selectedIds,
    selectItem,
    selectItems,
    updateItem,
    moveSelectedItems,
    canvasWidth,
    canvasHeight,
    zoomScale,
    setZoomScale,
    setViewSize,
    canvasBorder,
    canvasBorderThickness,
    settings,
    isRotated,
    currentPage,
    setCurrentPage,
    addPage,
    deletePage,
    togglePageForPrint,
    selectedPagesForPrint,
    requestPrint,
    selectedPrinterInfo,
    currentDpi,
    paperKey,
    splitMode,
    pageLayouts,
    batchRecords
  } = useStore(useShallow((state) => ({
    items: state.items,
    selectedIds: state.selectedIds,
    selectItem: state.selectItem,
    selectItems: state.selectItems,
    updateItem: state.updateItem,
    moveSelectedItems: state.moveSelectedItems,
    canvasWidth: state.canvasWidth,
    canvasHeight: state.canvasHeight,
    zoomScale: currentZoom(state),
    setZoomScale: state.setZoomScale,
    setViewSize: state.setViewSize,
    canvasBorder: state.canvasBorder,
    canvasBorderThickness: state.canvasBorderThickness,
    settings: state.settings,
    isRotated: state.isRotated,
    currentPage: state.currentPage,
    setCurrentPage: state.setCurrentPage,
    addPage: state.addPage,
    deletePage: state.deletePage,
    togglePageForPrint: state.togglePageForPrint,
    selectedPagesForPrint: state.selectedPagesForPrint,
    requestPrint: state.requestPrint,
    selectedPrinterInfo: state.selectedPrinterInfo,
    currentDpi: state.currentDpi,
    paperKey: state.printerProfile?.paper_preset,
    splitMode: state.splitMode,
    pageLayouts: state.pageLayouts,
    batchRecords: state.batchRecords
  })));

  const isPanning = useCanvasKeyboard();
  const containerRef = useRef(null);
  useEffect(() => {
    const container = containerRef.current;
    const measure = () => {
      const style = getComputedStyle(container);
      const inner = (size, ...sides) => size - sides.reduce((sum, side) => sum + parseFloat(style[side]), 0);
      setViewSize(inner(container.clientWidth, 'paddingLeft', 'paddingRight'),
        inner(container.clientHeight, 'paddingTop', 'paddingBottom') - PAGE_HEADER_PX);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(container);
    return () => observer.disconnect();
  }, [setViewSize]);

  // Zooming with the wheel keeps the spot under the pointer where it is.
  const wheelSpot = useRef(null);
  useEffect(() => {
    const container = containerRef.current;
    const zoomWithWheel = event => {
      if (!event.ctrlKey && !event.metaKey) return;
      event.preventDefault();
      const zoom = currentZoom(useStore.getState());
      const page = event.target.closest('[data-label-page]');
      const box = page?.getBoundingClientRect();
      wheelSpot.current = page && { page, clientX: event.clientX, clientY: event.clientY,
        x: (event.clientX - box.left) / zoom, y: (event.clientY - box.top) / zoom };
      // A mouse wheel reports about 100 per notch and a touchpad a few at a time.
      setZoomScale(zoom * Math.exp(-Math.max(-100, Math.min(100, event.deltaY)) * 0.002));
      if (currentZoom(useStore.getState()) === zoom) wheelSpot.current = null; // It cannot go any further.
    };
    container.addEventListener('wheel', zoomWithWheel, { passive: false });
    return () => container.removeEventListener('wheel', zoomWithWheel);
  }, [setZoomScale]);
  useLayoutEffect(() => {
    const spot = wheelSpot.current;
    if (!spot) return;
    const box = spot.page.getBoundingClientRect();
    containerRef.current.scrollBy(box.left + spot.x * zoomScale - spot.clientX, box.top + spot.y * zoomScale - spot.clientY);
  }, [zoomScale]);
  // The sheet with the settings covers the lower half of a small window, and the list of objects can name one out of view.
  const isInspectorOpen = useStore(state => state.isInspectorOpen);
  const revealCount = useStore(state => state.revealCount);
  const revealed = useRef(revealCount);
  useEffect(() => {
    const isWheelZoom = Boolean(wheelSpot.current), isAsked = revealed.current !== revealCount;
    wheelSpot.current = null;
    revealed.current = revealCount;
    const state = useStore.getState();
    const selected = state.items.filter(({ id }) => state.selectedIds.includes(id));
    const page = containerRef.current.querySelector(`[data-label-page="${state.currentPage}"]`);
    if (!(isAsked || (isInspectorOpen && !isWheelZoom)) || !selected.length || !page) return;
    const box = boundsOf(selected), sheet = page.getBoundingClientRect(), view = containerRef.current.getBoundingClientRect();
    // Nothing moves while all of it can be seen.
    const distance = (start, size, from, room) => start >= from && start + size <= from + room ? 0 : start + size / 2 - from - room / 2;
    containerRef.current.scrollBy(
      distance(sheet.left + (box.x + WORKSPACE_PAD) * zoomScale, box.width * zoomScale, view.left, view.width),
      distance(sheet.top + (box.y + WORKSPACE_PAD) * zoomScale, box.height * zoomScale, view.top, view.height)
    );
  }, [isInspectorOpen, currentPage, zoomScale, revealCount]);
  const cvThick = canvasBorderThickness || 4;

  const dotsPerMm = (currentDpi || settings.default_dpi || 203) / 25.4;
  const printPx = selectedPrinterInfo?.width_px
    ? printWidthPx(selectedPrinterInfo, paperKey) : Math.round((settings.print_width_mm || 48) * dotsPerMm);
  const fit = selectedPrinterInfo?.width_px
    ? labelFit({ canvasWidth, canvasHeight, isRotated, splitMode }, selectedPrinterInfo, paperKey) : null;
  const marginPx = fit?.kind === 'margins' ? fit.marginPx : 0;
  const showsJoins = fit ? fit.kind === 'strips' : splitMode;
  const runsAlong = fit ? isTurned(isRotated, selectedPrinterInfo, paperKey) : isRotated;
  const visibleRecords = (batchRecords || [{}]).slice(0, 10);
  
  const pages = getPageIndices({ items, pageLayouts, currentPage });
  
  const { menu, closeMenu, ...interactions } = useCanvasInteractions({
    items, selectedIds, currentPage, canvasWidth, canvasHeight, zoomScale, isPanning, updateItem, moveSelectedItems, setCurrentPage, selectItem, selectItems
  });

  /** Scroll with Space or the middle mouse button held. */
  const pan = event => {
    if (!isPanning && event.button !== 1) return;
    event.preventDefault();
    let { clientX, clientY } = event;
    followPointer(pointer => {
      containerRef.current?.scrollBy(clientX - pointer.clientX, clientY - pointer.clientY);
      ({ clientX, clientY } = pointer);
    });
  };

  return (
    <div 
      ref={containerRef}
      onPointerDown={pan}
      className={`flex-1 flex flex-col items-center p-2 sm:p-8 bg-neutral-100 dark:bg-neutral-900 transition-colors duration-300 gap-8 overflow-auto [scrollbar-gutter:stable] ${isPanning ? 'cursor-grab select-none active:cursor-grabbing' : ''}`}
    >
      <div className="flex flex-col self-start mx-auto gap-10 min-h-max min-w-max pb-16">
        {visibleRecords.map((record, rIdx) => (
          <div key={rIdx} className="flex flex-col items-center gap-4">
            {batchRecords.length > 1 && (
              <h3 className="text-sm font-medium text-neutral-800 dark:text-neutral-200">
                Row {rIdx + 1}{rIdx === 9 && batchRecords.length > 10 ? ` (showing 10 of ${batchRecords.length})` : ''}
              </h3>
            )}

            {pages.map((pageIndex, pageIdx) => {
              const pageItems = getPageItems(items, pageIndex);
              const layout = getPageLayout({ pageLayouts }, pageIndex);

              const isActive = currentPage === pageIndex;
              const showControls = (rIdx === 0);
              const isSelectedForPrint = selectedPagesForPrint.includes(pageIndex);

              return (
                <CanvasPagePreview key={`${rIdx}-${pageIndex}`} pageIndex={pageIndex} pageNumber={pageIdx + 1} pageCount={pages.length}
                  pageItems={pageItems} layout={layout} record={record} isActive={isActive} showControls={showControls}
                  isSelectedForPrint={isSelectedForPrint} rootRef={containerRef}
                  view={{ canvasWidth, canvasHeight, zoomScale, canvasBorder, cvThick, splitMode: showsJoins, isRotated: runsAlong, printPx, marginPx, selectedIds }}
                  interactions={{ isPanning, ...interactions }}
                  actions={{ setCurrentPage, togglePageForPrint, requestPrint, deletePage }} />
              );
            })}
          </div>
        ))}
      </div>

      <button
        onClick={addPage}
        className="py-3 px-8 border-2 border-dashed border-neutral-300 dark:border-neutral-700 text-neutral-700 dark:text-neutral-300 hover:bg-neutral-200 dark:hover:bg-neutral-800 transition-colors rounded-sm text-sm font-medium"
      >
        Add a label
      </button>

      <p className="text-sm text-neutral-600 dark:text-neutral-400 pointer-coarse:hidden">Hold Space and drag to move around. Hold Ctrl and scroll to zoom.</p>
      {menu && <CanvasMenu key={`${menu.x}-${menu.y}`} {...menu} onClose={closeMenu} />}
    </div>
  );
}
