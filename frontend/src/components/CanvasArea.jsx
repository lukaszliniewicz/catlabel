import React, { useRef, useState, useEffect } from 'react';
import { useStore } from '../store';
import { useShallow } from 'zustand/react/shallow';
import CanvasPagePreview from './CanvasPagePreview';
import CanvasCapture from './CanvasCapture';
import useCanvasKeyboard from './useCanvasKeyboard';
import useCanvasInteractions, { WORKSPACE_PAD, followPointer } from './useCanvasInteractions';
import { isTurned, labelFit, printWidthPx } from '../domain/labelFit';
import { getPageIndices, getPageItems, getPageLayout } from '../utils/canvasPages';

export default function CanvasArea() {
  const {
    items,
    selectedId,
    selectedIds,
    selectItem,
    selectItems,
    updateItem,
    moveSelectedItems,
    canvasWidth,
    canvasHeight,
    zoomScale: userZoomScale,
    isNarrowLayout,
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
    printPages,
    selectedPrinterInfo,
    currentDpi,
    paperKey,
    splitMode,
    pageLayouts,
    batchRecords
  } = useStore(useShallow((state) => ({
    items: state.items,
    selectedId: state.selectedId,
    selectedIds: state.selectedIds,
    selectItem: state.selectItem,
    selectItems: state.selectItems,
    updateItem: state.updateItem,
    moveSelectedItems: state.moveSelectedItems,
    canvasWidth: state.canvasWidth,
    canvasHeight: state.canvasHeight,
    zoomScale: state.zoomScale,
    isNarrowLayout: state.isNarrowLayout,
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
    printPages: state.printPages,
    selectedPrinterInfo: state.selectedPrinterInfo,
    currentDpi: state.currentDpi,
    paperKey: state.printerProfile?.paper_preset,
    splitMode: state.splitMode,
    pageLayouts: state.pageLayouts,
    batchRecords: state.batchRecords
  })));

  const isPanning = useCanvasKeyboard();
  const containerRef = useRef(null);
  const [availableWidth, setAvailableWidth] = useState(0);
  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const measure = () => {
      const style = getComputedStyle(container);
      setAvailableWidth(container.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(container);
    return () => observer.disconnect();
  }, []);
  const fitScale = isNarrowLayout && availableWidth > 0 ? Math.min(1, availableWidth / (canvasWidth + WORKSPACE_PAD * 2)) : 1;
  const zoomScale = userZoomScale * fitScale;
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
  
  const selectedItem = items.find((item) => item.id === selectedId);

  const interactions = useCanvasInteractions({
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
      className={`flex-1 flex flex-col items-center p-2 sm:p-8 bg-neutral-100 dark:bg-neutral-900 transition-colors duration-300 gap-8 overflow-auto ${isPanning ? 'cursor-grab select-none active:cursor-grabbing' : ''}`}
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
                  view={{ canvasWidth, canvasHeight, zoomScale, canvasBorder, cvThick, splitMode: showsJoins, isRotated: runsAlong, printPx, marginPx, selectedIds, selectedItem }}
                  interactions={{ isPanning, ...interactions }}
                  actions={{ setCurrentPage, togglePageForPrint, printPages, deletePage }} />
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

      <p className="text-sm text-neutral-600 dark:text-neutral-400">Hold Space and drag to move around.</p>

      <CanvasCapture />
    </div>
  );
}
