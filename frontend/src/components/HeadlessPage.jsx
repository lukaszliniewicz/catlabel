import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Layer, Line, Rect, Stage } from 'react-konva';
import { toPng } from 'html-to-image';
import CanvasItemNode from './CanvasItemNode';
import HtmlLabel from './HtmlLabel';
import { getPageItems, getPageLayout } from '../utils/canvasPages';
import { createRenderReadiness, nextPaint } from '../rendering/readiness';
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

  const [htmlReady, setHtmlReady] = useState(false);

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

  const captureBoth = useCallback(async (signal) => {
    if (!containerRef.current || completedRef.current) return;
    try {
      if (document.fonts?.ready) await document.fonts.ready;
      await readiness.wait(signal);
      await nextPaint();
      if (signal.aborted || completedRef.current) return;
      const stage = stageRef.current;
      // Export buffers use document pixels, independent of browser zoom/DPR.
      stage?.getLayers().forEach((layer) => layer.getCanvas().setPixelRatio(1));
      stage?.draw();
      const dataUrl = await toPng(containerRef.current, {
        pixelRatio: 1,
        style: { position: 'static' },
        backgroundColor: 'white',
        useCORS: true,
        cacheBust: true
      });
      if (signal.aborted || completedRef.current) return;
      completedRef.current = true;
      onReady(dataUrl);
    } catch (error) {
      if (!signal.aborted) reportError(error);
    }
  }, [onReady, reportError, readiness]);

  useEffect(() => {
    completedRef.current = false;
    const timeoutId = window.setTimeout(() => {
      reportError(new Error(`Label rendering timed out after ${RENDER_TIMEOUT_MS / 1000} seconds.`));
    }, RENDER_TIMEOUT_MS);

    return () => { completedRef.current = true; window.clearTimeout(timeoutId); };
  }, [reportError]);

  useEffect(() => {
    const controller = new AbortController();
    if (htmlReady) void captureBoth(controller.signal);
    return () => controller.abort();
  }, [htmlReady, captureBoth]);

  return (
    <RenderReadinessContext.Provider value={readiness}>
    <div ref={containerRef} style={{ width, height, position: 'absolute', backgroundColor: 'white' }}>
      <div style={{ position: 'absolute', inset: 0, zIndex: 1 }}>
        <HtmlLabel
          html={layoutHtml}
          record={record}
          width={width}
          height={height}
          onRenderComplete={handleHtmlReady}
          onRenderError={reportError}
        />
      </div>
      <div style={{ position: 'absolute', inset: 0, zIndex: 2 }}>
        <Stage ref={stageRef} width={width} height={height}>
          <Layer listening={false}>
            <Rect x={0} y={0} width={width} height={height} fill="transparent" listening={false} />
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
