import React, { useEffect, useRef, useState } from 'react';
import { Group, Layer, Line, Path, Rect, Stage, Transformer } from 'react-konva';
import { useStore } from '../store';
import CanvasItemNode from './CanvasItemNode';
import FloatingToolbar from './FloatingToolbar';
import HtmlLabel from './HtmlLabel';
import { WORKSPACE_PAD, boundsOf, isCutOff, isLine, keepsShape, localBox } from '../domain/geometry';

const CORNERS = ['top-left', 'top-right', 'bottom-left', 'bottom-right'];
const ENDS = ['middle-left', 'middle-right'];
const MIDDLES = [...ENDS, 'top-center', 'bottom-center'];
// Fingers need more room than a mouse pointer.
const HANDLE_PX = globalThis.matchMedia?.('(pointer: coarse)').matches ? 18 : 9;

export default function CanvasPagePreview({ pageIndex, pageNumber, pageCount, pageItems, layout, record, isActive, showControls, isSelectedForPrint, rootRef, view, interactions, actions }) {
  const { canvasWidth, canvasHeight, zoomScale, canvasBorder, cvThick, splitMode, isRotated, printPx, marginPx, selectedIds } = view;
  const { isPanning, trRef, snapLines, selectionBox, handleDragStart, handleDragMove, handleDragEnd, handleItemPointerDown, handleItemClick, handleEmptyPointerDown, handleEmptyClick } = interactions;
  const { setCurrentPage, togglePageForPrint, printPages, deletePage } = actions;
  const previewRef = useRef(null);
  const printBusy = useStore(state => state.isPreparingForPrint || state.isPrinting);
  const [visible, setVisible] = useState(() => typeof IntersectionObserver === 'undefined');
  const isInteractive = isActive && showControls;
  const renderContent = visible || isInteractive;
  const stageWidth = (canvasWidth + WORKSPACE_PAD * 2) * zoomScale;
  const stageHeight = (canvasHeight + WORKSPACE_PAD * 2) * zoomScale;
  const selected = pageItems.filter(item => selectedIds.includes(item.id));
  const hasFixedShape = selected.some(keepsShape);
  const handlesFor = () => {
    if (selected.some(keepsShape)) return CORNERS;
    if (selected.every(isLine)) return ENDS;
    const box = selected.length === 1 ? localBox(selected[0]) : boundsOf(selected);
    // A short side has no room for three handles. The one in the middle does more, as it also widens text.
    const hasRoom = Math.min(box.width, box.height) * zoomScale > 4 * HANDLE_PX;
    return hasRoom ? [...CORNERS, ...MIDDLES] : MIDDLES;
  };
  const cutOff = showControls ? pageItems.filter(item => isCutOff(item, canvasWidth, canvasHeight)).length : 0;
  const onEmptySpot = handler => event => { if (event.target === event.target.getStage() || event.target.hasName('bg-rect')) handler(event, pageIndex); };
  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined' || !previewRef.current) return;
    const observer = new IntersectionObserver(entries => setVisible(entries.some(entry => entry.isIntersecting)), {
      root: rootRef.current, rootMargin: '128px 0px'
    });
    observer.observe(previewRef.current);
    return () => observer.disconnect();
  }, [rootRef]);
  return (
    <div ref={previewRef} className="flex flex-col items-center gap-2 relative">
      <div className="flex min-w-72 flex-wrap items-center justify-between gap-x-4 px-2 mb-2" style={{ width: stageWidth }}>
        <div className="flex items-center gap-2">
          {(showControls && pageCount > 1) && (
            <label className="flex min-h-11 min-w-11 items-center justify-center">
            <input
              type="checkbox"
              checked={isSelectedForPrint}
              onChange={() => togglePageForPrint(pageIndex)}
              className="w-3.5 h-3.5 cursor-pointer accent-blue-600"
              aria-label={`Select label ${pageNumber} for printing`}
            />
            </label>
          )}
          {showControls ? <button type="button" aria-label={`Edit label ${pageNumber}`} aria-current={isActive ? 'page' : undefined}
            onClick={() => setCurrentPage(pageIndex)} className={`min-h-11 text-sm ${isActive ? 'font-semibold text-neutral-900 dark:text-white' : 'text-neutral-600 dark:text-neutral-300'}`}>
            Label {pageNumber}
          </button> : <span className="text-sm text-neutral-600 dark:text-neutral-300">Label {pageNumber}</span>}
        </div>
        {cutOff > 0 && <p role="status" className="text-sm text-neutral-800 dark:text-neutral-200">
          {cutOff === 1 ? 'One object does' : `${cutOff} objects do`} not fit.{' '}
          <button type="button" className="min-h-11 font-medium underline underline-offset-2" onClick={() => useStore.getState().fitPage(pageIndex)}>Fit everything on the label</button>
        </p>}
        {showControls && (
          <div className="flex gap-3">
            <button type="button"
              disabled={printBusy}
              onClick={() => printPages([pageIndex])}
              className="min-h-11 px-1 text-sm text-emerald-700 dark:text-emerald-400 hover:text-emerald-700 dark:hover:text-emerald-400 font-medium transition-colors disabled:opacity-50"
              aria-label={`Print label ${pageNumber}`} title="Print only this label"
            >
              {printBusy ? 'Printing…' : 'Print'}
            </button>
            <button type="button"
              aria-label={`Duplicate label ${pageNumber}`} onClick={() => useStore.getState().duplicatePage(pageIndex)}
              className="min-h-11 px-1 text-sm text-blue-700 dark:text-blue-300 hover:text-blue-600 font-medium transition-colors"
            >
              Duplicate
            </button>
            {pageCount > 1 && (
              <button type="button"
                aria-label={`Delete label ${pageNumber}`} onClick={() => deletePage(pageIndex)}
                className="min-h-11 px-1 text-sm text-red-700 dark:text-red-300 hover:text-red-600 font-medium transition-colors"
              >
                Delete
              </button>
            )}
          </div>
        )}
      </div>

      <div data-label-page
        className={`relative transition-[box-shadow,opacity] duration-300 bg-white shadow-md ${isActive ? 'ring-1 ring-blue-400' : 'opacity-60 hover:opacity-100 cursor-pointer'}`}
        style={{
          width: stageWidth,
          height: stageHeight,
          transformOrigin: 'top left'
        }}
        onClick={() => {
          if (!isActive) {
            setCurrentPage(pageIndex);
          }
        }}
      >
        {renderContent ? <>
        <div
          style={{
            position: 'relative',
            width: stageWidth,
            height: stageHeight
          }}
        >
          {/* BASE HTML LAYER */}
          <div
            style={{
              position: 'absolute',
              top: WORKSPACE_PAD * zoomScale,
              left: WORKSPACE_PAD * zoomScale,
              width: canvasWidth * zoomScale,
              height: canvasHeight * zoomScale,
              overflow: 'hidden'
            }}
          >
            <div style={{
              transform: `scale(${zoomScale})`,
              transformOrigin: 'top left',
              width: canvasWidth,
              height: canvasHeight
            }}>
              <HtmlLabel
                html={layout?.htmlContent || ''}
                record={record}
                width={canvasWidth}
                height={canvasHeight}
                canvasBorder="none"
              />
            </div>
          </div>

          {/* KONVA OVERLAY LAYER */}
          <div style={{ position: 'absolute', inset: 0, zIndex: 2 }}>
          <Stage
            listening={isInteractive}
            width={stageWidth}
            height={stageHeight}
            scale={{ x: zoomScale, y: zoomScale }}
            onPointerDown={onEmptySpot(handleEmptyPointerDown)}
            onPointerClick={onEmptySpot(handleEmptyClick)}
          >
            <Layer>
              <Rect
                x={0}
                y={0}
                width={canvasWidth + WORKSPACE_PAD * 2}
                height={canvasHeight + WORKSPACE_PAD * 2}
                fill="transparent"
                name="bg-rect"
                preventDefault={false}
              />

              <Group x={WORKSPACE_PAD} y={WORKSPACE_PAD}>
                <Rect
                  x={0}
                  y={0}
                  width={canvasWidth}
                  height={canvasHeight}
                  stroke="#e5e5e5"
                  strokeWidth={1}
                  dash={[4, 4]}
                  listening={false}
                />

                <Path
                  stroke="#a3a3a3"
                  strokeWidth={1}
                  listening={false}
                  data={`
                    M -${WORKSPACE_PAD} 0 L -5 0 M 0 -${WORKSPACE_PAD} L 0 -5
                    M ${canvasWidth + 5} 0 L ${canvasWidth + WORKSPACE_PAD} 0 M ${canvasWidth} -${WORKSPACE_PAD} L ${canvasWidth} -5
                    M -${WORKSPACE_PAD} ${canvasHeight} L -5 ${canvasHeight} M 0 ${canvasHeight + 5} L 0 ${canvasHeight + WORKSPACE_PAD}
                    M ${canvasWidth + 5} ${canvasHeight} L ${canvasWidth + WORKSPACE_PAD} ${canvasHeight} M ${canvasWidth} ${canvasHeight + 5} L ${canvasWidth} ${canvasHeight + WORKSPACE_PAD}
                  `}
                />

                {canvasBorder === 'box' && <Rect x={0} y={0} width={canvasWidth} height={canvasHeight} stroke="black" strokeWidth={cvThick} listening={false} />}
                {canvasBorder === 'top' && <Line points={[0, 0, canvasWidth, 0]} stroke="black" strokeWidth={cvThick} listening={false} />}
                {canvasBorder === 'bottom' && <Line points={[0, canvasHeight, canvasWidth, canvasHeight]} stroke="black" strokeWidth={cvThick} listening={false} />}
                {canvasBorder === 'cut_line' && <Line points={[0, canvasHeight, canvasWidth, canvasHeight]} stroke="black" strokeWidth={cvThick} dash={[10, 10]} listening={false} />}

                {splitMode && (
                  <>
                    {!isRotated ? (
                      Array.from({ length: Math.ceil(canvasWidth / printPx) - 1 }).map((_, index) => (
                        <Line
                          key={`split-v-${index}`}
                          points={[(index + 1) * printPx, 0, (index + 1) * printPx, canvasHeight]}
                          stroke="#ef4444"
                          strokeWidth={2}
                          dash={[10, 10]}
                          listening={false}
                        />
                      ))
                    ) : (
                      Array.from({ length: Math.ceil(canvasHeight / printPx) - 1 }).map((_, index) => (
                        <Line
                          key={`split-h-${index}`}
                          points={[0, (index + 1) * printPx, canvasWidth, (index + 1) * printPx]}
                          stroke="#ef4444"
                          strokeWidth={2}
                          dash={[10, 10]}
                          listening={false}
                        />
                      ))
                    )}
                  </>
                )}

                {pageItems.map((item) => (
                  <CanvasItemNode
                    key={item.id}
                    item={item}
                    record={record}
                    canvasWidth={canvasWidth}
                    canvasHeight={canvasHeight}
                    interactive={isInteractive && !isPanning}
                    zoomScale={zoomScale}
                    onPointerDown={handleItemPointerDown}
                    onPointerClick={handleItemClick}
                    onDragStart={handleDragStart}
                    onDragMove={handleDragMove}
                    onDragEnd={handleDragEnd}
                  />
                ))}

                {marginPx > 0 && [0, (isRotated ? canvasHeight : canvasWidth) - marginPx].map(edge => (
                  <Rect
                    key={edge}
                    x={isRotated ? 0 : edge}
                    y={isRotated ? edge : 0}
                    width={isRotated ? canvasWidth : marginPx}
                    height={isRotated ? marginPx : canvasHeight}
                    fill="#737373"
                    opacity={0.25}
                    listening={false}
                  />
                ))}

                <Rect
                  x={0}
                  y={0}
                  width={canvasWidth}
                  height={canvasHeight}
                  stroke="#ef4444"
                  strokeWidth={1.5 / zoomScale}
                  dash={[4, 4]}
                  opacity={0.6}
                  listening={false}
                />

                {isInteractive && snapLines.map((line, index) => (
                  <Line key={index} points={line.points} stroke={line.stroke} strokeWidth={1 / zoomScale} dash={[4 / zoomScale, 4 / zoomScale]} listening={false} />
                ))}

                {isInteractive && selectionBox && (
                  <Rect
                    x={selectionBox.x}
                    y={selectionBox.y}
                    width={selectionBox.width}
                    height={selectionBox.height}
                    fill="rgba(59, 130, 246, 0.3)"
                    stroke="#3b82f6"
                    strokeWidth={1 / zoomScale}
                    listening={false}
                  />
                )}

                {isInteractive && !isPanning && (
                  <Transformer
                    ref={trRef}
                    borderStroke="#2563eb"
                    borderDash={[4, 4]}
                    borderStrokeWidth={2}
                    anchorSize={HANDLE_PX}
                    anchorStroke="#2563eb"
                    anchorFill="#ffffff"
                    anchorStrokeWidth={2}
                    enabledAnchors={handlesFor()}
                    shiftBehavior={hasFixedShape ? 'none' : 'default'}
                    flipEnabled={false}
                    boundBoxFunc={(oldBox, newBox) => {
                      const isTooSmall = side => newBox[side] < 5 && newBox[side] < oldBox[side] - 0.1; // Rounding is no change.
                      return isTooSmall('width') || isTooSmall('height') ? oldBox : newBox;
                    }}
                  />
                )}
              </Group>
            </Layer>
          </Stage>
          </div>
        </div>
        </> : <div className="flex h-full items-center justify-center p-4 text-xs text-neutral-500">Preview loads when visible.</div>}
        {isInteractive && selected.length > 0 && !isPanning && (
          <FloatingToolbar
            items={selected}
            zoomScale={zoomScale}
            canvasWidth={canvasWidth}
            canvasHeight={canvasHeight}
          />
        )}
      </div>
    </div>
  );
}
