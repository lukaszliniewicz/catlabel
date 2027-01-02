import React, { useEffect, useMemo, useRef, useState } from 'react';
import { fontFamily } from '../domain/fonts';
import { applyVarsToHtml } from '../domain/variables';
import { processHtmlDynamicElements } from '../utils/rendering';
import { sanitizeLabelHtml } from '../utils/htmlSecurity';
import { useStore } from '../store';

export default function HtmlLabel({
  html,
  record,
  width,
  height,
  onRenderComplete,
  onRenderError
}) {
  const containerRef = useRef(null);
  const family = `${fontFamily(useStore((state) => state.settings?.default_font))}, sans-serif`;
  const fontsVersion = useStore((state) => state.fontsVersion);
  const processedHtml = useMemo(() => sanitizeLabelHtml(applyVarsToHtml(html || '', record)), [html, record]);
  const [isReady, setIsReady] = useState(false);
  const [problem, setProblem] = useState('');

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return undefined;

    let cancelled = false;
    setIsReady(false);
    setProblem('');
    container.innerHTML = processedHtml;
    void container.offsetHeight; // The browser asks for a font when it lays out text in it.

    const process = async () => {
      try {
        if (document.fonts?.ready) {
          await document.fonts.ready;
        }
      } catch (error) {
        if (!cancelled) onRenderError?.(error);
        return;
      }

      if (cancelled) return;

      try {
        await processHtmlDynamicElements(container, width, height, () => cancelled);
      } catch (error) {
        if (cancelled) return;
        if (onRenderError) { onRenderError(error); return; }
        // Show what there is in the editor, and what is wrong with it.
        setProblem(error.message);
      }

      if (cancelled) return;

      setIsReady(true);

      if (onRenderComplete) {
        requestAnimationFrame(() => {
          requestAnimationFrame(() => {
            if (!cancelled) {
              onRenderComplete();
            }
          });
        });
      }
    };

    process();

    return () => {
      cancelled = true;
    };
  }, [processedHtml, width, height, family, fontsVersion, onRenderComplete, onRenderError]);

  return (
    <div
      style={{
        width,
        height,
        overflow: 'hidden',
        position: 'relative',
        backgroundColor: 'white',
        color: 'black',
        fontFamily: family,
        opacity: isReady ? 1 : 0
      }}
    >
      <div
        ref={containerRef}
        style={{ width: '100%', height: '100%' }}
      />
      {problem && <p role="alert" style={{ position: 'absolute', insetInline: 0, top: 0, padding: '2px 6px', font: '12px/1.4 sans-serif', color: '#991b1b', background: '#fef2f2' }}>{problem}</p>}
    </div>
  );
}
