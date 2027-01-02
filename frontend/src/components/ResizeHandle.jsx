import React, { useRef } from 'react';

/** The edge of a panel beside the canvas. Drag it, or use the arrow keys, to change the width. */
export default function ResizeHandle({ label, side, panel: { width, least, most, resize } }) {
  const start = useRef(null);
  // A panel on the left grows to the right, and the other way round.
  const outwards = side === 'left' ? 1 : -1;
  const end = event => {
    if (start.current?.pointerId !== event.pointerId) return;
    start.current = null;
    if (event.currentTarget.hasPointerCapture?.(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
  };
  return <div role="separator" aria-label={label} aria-orientation="vertical" aria-valuemin={least} aria-valuemax={most} aria-valuenow={width} tabIndex={0}
    className={`absolute inset-y-0 z-10 w-2 cursor-col-resize touch-none transition-colors hover:bg-blue-500 focus-visible:outline-2 focus-visible:outline-blue-600 ${side === 'left' ? 'right-0' : 'left-0'}`}
    onPointerDown={event => {
      if (event.pointerType === 'mouse' && event.button !== 0) return;
      event.preventDefault();
      start.current = { pointerId: event.pointerId, x: event.clientX, width };
      event.currentTarget.setPointerCapture?.(event.pointerId);
    }}
    onPointerMove={event => {
      if (start.current?.pointerId === event.pointerId) resize(start.current.width + outwards * (event.clientX - start.current.x));
    }}
    onPointerUp={end} onPointerCancel={end} onLostPointerCapture={() => { start.current = null; }}
    onKeyDown={event => {
      const step = { ArrowRight: 10, ArrowLeft: -10 }[event.key];
      if (!step) return;
      event.preventDefault();
      resize(width + outwards * step);
    }} />;
}
