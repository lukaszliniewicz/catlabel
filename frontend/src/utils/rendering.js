import { useEffect, useState } from 'react';
import { useResourceReady } from '../rendering/useResourceReady';
import { CodeRenderCache } from './codeCache';

let barcodeModulePromise;
let qrCodeModulePromise;
const getBarcodeModule = () => {
  barcodeModulePromise ||= import('bwip-js').then((module) => module.default || module).catch(error => { barcodeModulePromise = null; throw error; });
  return barcodeModulePromise;
};
const getQrCodeModule = () => {
  qrCodeModulePromise ||= import('qrcode').then((module) => module.default || module).catch(error => { qrCodeModulePromise = null; throw error; });
  return qrCodeModulePromise;
};

const codeCache = new CodeRenderCache();
const renderCode = (type, value, format, scale) => codeCache.getOrCreate(JSON.stringify([type, value, format, scale]), async () => {
  if (type === 'barcode') {
    const bwipjs = await getBarcodeModule();
    const canvas = document.createElement('canvas');
    bwipjs.toCanvas(canvas, { bcid: format, text: value, scale, includetext: false, backgroundcolor: 'FFFFFF' });
    return canvas.toDataURL('image/png');
  }
  const QRCode = await getQrCodeModule();
  return QRCode.toDataURL(value, { margin: 1, scale, color: { dark: '#000000', light: '#FFFFFF' } });
});

const IMAGE_LOAD_TIMEOUT_MS = 8_000;

const loadInjectedImage = (src) => new Promise((resolve) => {
  const image = document.createElement('img');
  let settled = false;
  const finish = (value) => {
    if (settled) return;
    settled = true;
    window.clearTimeout(timeoutId);
    resolve(value);
  };
  const timeoutId = window.setTimeout(() => finish(null), IMAGE_LOAD_TIMEOUT_MS);
  image.onload = () => finish(image);
  image.onerror = () => finish(null);
  image.src = src;
});

export const processHtmlDynamicElements = async (container, width, height, isCancelled) => {
  // One broken code must not keep the rest of the label from being laid out.
  let problem = null;

  // 1. Process codes (QR/Barcode)
  const codeEls = Array.from(container.querySelectorAll('.catlabel-code'));

  for (const el of codeEls) {
    if (isCancelled && isCancelled()) return;

    const type = el.getAttribute('data-type');
    const format = el.getAttribute('data-format') || 'code128';
    const value = el.getAttribute('data-value') || '';

    if (!value) {
      el.innerHTML = '';
      continue;
    }

    try {
      let dataUrl = null;

      if (type === 'barcode') {
        dataUrl = await renderCode(type, value, format, 8);
      } else if (type === 'qrcode') {
        dataUrl = await renderCode(type, value, '', 16);
      }

      if (dataUrl) {
        const image = await loadInjectedImage(dataUrl);
        if (isCancelled && isCancelled()) return;

        if (!image) throw new Error('A generated label code could not be loaded.');
        if (image) {
          image.style.maxWidth = '100%';
          image.style.maxHeight = '100%';
          image.style.width = '100%';
          image.style.height = '100%';
          image.style.objectFit = 'contain';
          el.replaceChildren(image);
        }
      }
    } catch (error) {
      problem ??= new Error(`A label code could not be generated: ${error.message || error}`, { cause: error });
      el.textContent = '?';
    }
  }

  if (isCancelled && isCancelled()) return;

  // 2. Wait for all injected images to load
  const imgEls = Array.from(container.querySelectorAll('img'));
  await Promise.all(imgEls.map((img) => {
    if (img.complete) {
      if (!img.naturalWidth) return Promise.reject(new Error('An HTML label image could not be loaded.'));
      return Promise.resolve();
    }
    return new Promise((resolve, reject) => {
      const finish = (error) => {
        window.clearTimeout(timeoutId);
        img.removeEventListener('load', onLoad);
        img.removeEventListener('error', onError);
        if (error) reject(error); else resolve();
      };
      const onLoad = () => finish(null);
      const onError = () => finish(new Error('An HTML label image could not be loaded.'));
      const timeoutId = window.setTimeout(() => finish(new Error('An HTML label image timed out.')), IMAGE_LOAD_TIMEOUT_MS);
      img.addEventListener('load', onLoad, { once: true });
      img.addEventListener('error', onError, { once: true });
    });
  }));

  if (isCancelled && isCancelled()) return;

  // Lock the marked boxes first, so that the layout does not move while text grows.
  const boxes = Array.from(container.querySelectorAll('.bound-box'), box => ({ box, width: box.offsetWidth, height: box.offsetHeight }));
  for (const { box, width: boxWidth, height: boxHeight } of boxes) {
    Object.assign(box.style, { width: `${Math.max(1, boxWidth)}px`, height: `${Math.max(1, boxHeight)}px`, flex: 'none',
      minWidth: 'unset', minHeight: 'unset', maxWidth: 'unset', maxHeight: 'unset' });
  }

  const groups = new Map();
  for (const el of container.querySelectorAll('.auto-text')) {
    const box = boxOfText(el, container);
    groups.set(box, [...(groups.get(box) || []), el]);
  }
  for (const [box, texts] of groups) scaleTexts(box, texts);

  if (problem) throw problem;
};

/** Find the box that a text should fill: the marked one, or the nearest that does not grow with the text. */
const boxOfText = (el, container) => {
  const marked = el.closest('.bound-box');
  if (marked && container.contains(marked)) return marked;
  const sizeWith = (fontSize, box) => {
    el.style.fontSize = fontSize;
    return [box.offsetWidth, box.offsetHeight].join();
  };
  let box = el.parentElement;
  while (box !== container && sizeWith('1px', box) !== sizeWith('500px', box)) box = box.parentElement;
  return box;
};

/** Give the texts in a box the largest font size at which the box still holds them. */
const scaleTexts = (box, texts) => {
  const setSize = size => { for (const el of texts) el.style.fontSize = `${size}px`; };
  for (const el of texts) Object.assign(el.style, { width: '100%', height: 'auto' });
  setSize(1);
  const style = getComputedStyle(box);
  const inner = (size, ...sides) => size - sides.reduce((sum, side) => sum + (parseFloat(style[side]) || 0), 0);
  const width = inner(box.clientWidth, 'paddingLeft', 'paddingRight');
  const height = inner(box.clientHeight, 'paddingTop', 'paddingBottom');
  // Other content may reach beyond the box already.
  const widest = Math.max(box.clientWidth, box.scrollWidth), tallest = Math.max(box.clientHeight, box.scrollHeight);
  const fits = size => {
    setSize(size);
    // Allow for a pixel lost to rounding.
    return box.scrollWidth <= widest + 1 && box.scrollHeight <= tallest + 1
      && texts.every(el => el.scrollWidth <= Math.min(width, el.clientWidth) + 1 && el.scrollHeight <= height + 1);
  };
  let low = 1, high = 500;
  while (high - low > 0.5) {
    const middle = (low + high) / 2;
    if (fits(middle)) low = middle; else high = middle;
  }
  setSize(Math.floor(low * 10) / 10);
};

export const useCodeGenerator = (type, data, barcodeType) => {
  const [result, setResult] = useState(null);
  const hasData = data != null && String(data).length > 0;
  const [emptyError] = useState(() => new Error('A label code has no value.'));
  const key = JSON.stringify([type, data, barcodeType]);
  const current = result?.key === key ? result : null;
  useResourceReady(hasData && Boolean(current), hasData ? current?.error : emptyError);

  useEffect(() => {
    const setSrc = (src, error = null) => setResult({ key, src, error });
    let cancelled = false;

    const generate = async () => {
      if (!hasData || (type !== 'barcode' && type !== 'qrcode')) {
        if (!cancelled) setSrc(null);
        return;
      }

      if (type === 'barcode') {
        try {
          let bcid = 'code128';
          if (barcodeType === 'code39') bcid = 'code39';
          if (barcodeType === 'ean13') bcid = 'ean13';

          const dataUrl = await renderCode(type, String(data), bcid, 12);
          if (!cancelled) {
            setSrc(dataUrl);
          }
        } catch (error) {
          console.error('Failed to generate barcode', error);
          if (!cancelled) setSrc(null, error);
        }

        return;
      }

      try {
        const dataUrl = await renderCode(type, String(data), '', 24);

        if (!cancelled) {
          setSrc(dataUrl);
        }
      } catch (error) {
        console.error('Failed to generate QR code', error);
        if (!cancelled) setSrc(null, error);
      }
    };

    generate();

    return () => {
      cancelled = true;
    };
  }, [barcodeType, data, type, key, hasData]);

  return current?.src || null;
};
