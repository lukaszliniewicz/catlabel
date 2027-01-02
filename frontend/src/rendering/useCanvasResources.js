import { useEffect, useRef, useState } from 'react';
import { fontFamily } from '../domain/fonts';
import { processHtmlDynamicElements } from '../utils/rendering';
import { sanitizeLabelHtml } from '../utils/htmlSecurity';
import { pictureOf } from './capture';
import { renderCode } from './codes';
import { loadRenderImage } from './readiness';
import { useResourceReady } from './useResourceReady';

export function useCanvasImage(url) {
  const [loaded, setLoaded] = useState(null);
  const current = loaded?.url === url ? loaded : null;
  useResourceReady(!url || Boolean(current), current?.error);
  useEffect(() => {
    if (!url) return undefined;
    const controller = new AbortController();
    loadRenderImage(url, controller.signal).then(
      (image) => { if (!controller.signal.aborted) setLoaded({ url, image }); },
      (error) => { if (!controller.signal.aborted) setLoaded({ url, image: null, error }); }
    );
    return () => controller.abort();
  }, [url]);
  return { image: current?.image || null, error: current?.error };
}

const NO_CONTENT = new Error('A label code has no value.');

/** Return the picture of a code and, if there is none, what is wrong. */
export function useCodeImage(type, data, format, width, height) {
  const [result, setResult] = useState(null);
  const value = String(data ?? '');
  const key = JSON.stringify([type, value, format, width, height]);
  const current = result?.key === key ? result : null;
  const error = value ? current?.error : NO_CONTENT;
  useResourceReady(Boolean(error || current), error);
  useEffect(() => {
    if (!value) return undefined;
    const controller = new AbortController();
    const finish = outcome => { if (!controller.signal.aborted) setResult({ key, ...outcome }); };
    renderCode(type, value, format, width, height).then(src => loadRenderImage(src, controller.signal))
      .then(image => finish({ image }), reason => finish({ error: reason }));
    return () => controller.abort();
  }, [key, type, value, format, width, height]);
  return { image: value && current?.image || null, error };
}

export function useHtmlRasterizer(html, width, height, font) {
  const [result, setResult] = useState(null);
  const generationRef = useRef(null);
  const matches = result?.html === html && result?.width === width && result?.height === height && result?.font === font;
  useResourceReady(!html || Boolean(matches), matches ? result?.error : null);
  useEffect(() => {
    if (!html || width <= 0 || height <= 0) return undefined;
    const controller = new AbortController();
    const generation = {};
    generationRef.current = generation;
    const container = document.createElement('div');
    Object.assign(container.style, {
      position: 'fixed', left: '-9999px', top: '0', overflow: 'hidden',
      boxSizing: 'border-box', pointerEvents: 'none', backgroundColor: 'transparent',
      color: 'black', width: `${width}px`, height: `${height}px`,
      fontFamily: `${fontFamily(font)}, sans-serif`, containerType: 'size'
    });
    container.innerHTML = sanitizeLabelHtml(html);
    document.body.appendChild(container);
    void container.offsetHeight; // The browser asks for a font when it lays out text in it.
    const active = () => !controller.signal.aborted && generationRef.current === generation;
    const rasterize = async () => {
      try {
        if (document.fonts?.ready) await document.fonts.ready;
        if (!active()) return;
        await processHtmlDynamicElements(container, () => !active());
        if (!active()) return;
        const image = await pictureOf(container, width, height, controller.signal);
        if (active()) setResult({ html, width, height, font, image });
      } catch (error) {
        if (active()) setResult({ html, width, height, font, image: null, error });
      } finally {
        container.remove();
      }
    };
    void rasterize();
    return () => { controller.abort(); container.remove(); };
  }, [html, width, height, font]);
  return { image: matches ? result.image : null, error: matches ? result.error : undefined };
}
