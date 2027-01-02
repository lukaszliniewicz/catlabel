import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Layer, Line, Rect, Stage } from 'react-konva';
import CanvasItemNode from './CanvasItemNode';
import HtmlLabel from './HtmlLabel';
import { getPageItems, getPageLayout } from '../utils/canvasPages';
import { drawLabel, pictureOf } from '../rendering/capture';
import { createRenderReadiness } from '../rendering/readiness';
import { RenderReadinessContext } from '../rendering/useResourceReady';

const renderCanvasBorder = (canvasState) => {
  const width = Math.max(1, Number(canvasState?.width) || 384);
  const height = Math.max(1, Number(canvasState?.height) || 384);
  const thickness = canvasState?.canvasBorderThickness || 4;

  if (canvasState?.canvasBorder === 'box') {
    return <Rect width={width} height={height} stroke="black" strokeWidth={thickness} listening={false} />;
  }

  if (canvasState?.canvasBorder === 'top') {
    return <Line points={[0, 0, width, 0]} stroke="black" strokeWidth={thickness} listening={false} />;
  }

  if (canvasState?.canvasBorder === 'bottom') {
    return <Line points={[0, height, width, height]} stroke="black" strokeWidth={thickness} listening={false} />;
  }

  if (canvasState?.canvasBorder === 'cut_line') {
    return <Line points={[0, height, width, height]} stroke="black" strokeWidth={thickness} dash={[10, 10]} listening={false} />;
  }

  return null;
};

const RENDER_TIMEOUT_MS = 20_000;

/** Draw one page of a prepared design for one row and hand over the picture. */
export default function HeadlessPage({ state, record, pageIndex, onReady, onError }) {
  const stageRef = useRef(null);
  const containerRef = useRef(null);
  const completedRef = useRef(false);
  const [readiness] = useState(createRenderReadiness);
  const width = Math.max(1, Number(state?.width) || 384);
  const height = Math.max(1, Number(state?.height) || 384);
  const layoutHtml = getPageLayout(state, pageIndex).htmlContent || '';
  const pageItems = useMemo(() => getPageItems(state?.items || [], pageIndex), [state?.items, pageIndex]);

  const [htmlReady, setHtmlReady] = useState(!layoutHtml);

  const reportError = useCallback((error) => {
    if (completedRef.current) return;
    completedRef.current = true;
    const normalizedError = error instanceof Error ? error : new Error(String(error));
    console.error('Headless render failed', normalizedError);
    onError?.(normalizedError);
  }, [onError]);

  const handleHtmlReady = useCallback(() => {
    setHtmlReady(true);
  }, []);

  const capture = useCallback(async (signal) => {
    if (completedRef.current) return;
    try {
      await readiness.wait(signal);
      const html = containerRef.current ? [await pictureOf(containerRef.current, width, height, signal)] : [];
      if (signal.aborted || completedRef.current) return;
      const dataUrl = drawLabel(width, height, [...html, stageRef.current.toCanvas({ pixelRatio: 1 })]);
      completedRef.current = true;
      onReady(dataUrl);
    } catch (error) {
      if (!signal.aborted) reportError(error);
    }
  }, [onReady, reportError, readiness, width, height]);

  useEffect(() => {
    completedRef.current = false;
    const timeoutId = window.setTimeout(() => {
      reportError(new Error(`Label rendering timed out after ${RENDER_TIMEOUT_MS / 1000} seconds.`));
    }, RENDER_TIMEOUT_MS);

    return () => { completedRef.current = true; window.clearTimeout(timeoutId); };
  }, [reportError]);

  useEffect(() => {
    const controller = new AbortController();
    if (htmlReady) void capture(controller.signal);
    return () => controller.abort();
  }, [htmlReady, capture]);

  return (
    <RenderReadinessContext.Provider value={readiness}>
    <div style={{ width, height, position: 'absolute', backgroundColor: 'white' }}>
      {layoutHtml && <div ref={containerRef} style={{ width, height }}>
        <HtmlLabel
          html={layoutHtml}
          record={record}
          width={width}
          height={height}
          onRenderComplete={handleHtmlReady}
          onRenderError={reportError}
        />
      </div>}
      <div style={{ position: 'absolute', inset: 0 }}>
        <Stage ref={stageRef} width={width} height={height}>
          <Layer listening={false}>
            {renderCanvasBorder(state)}
            {pageItems.map((item) => (
              <CanvasItemNode
                key={item.id}
                item={item}
                record={record}
                canvasWidth={width}
                canvasHeight={height}
              />
            ))}
          </Layer>
        </Stage>
      </div>
    </div>
    </RenderReadinessContext.Provider>
  );
}
