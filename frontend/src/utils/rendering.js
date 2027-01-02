import { isRemoteImage, REMOTE_IMAGE } from '../rendering/readiness';
import { renderCode } from '../rendering/codes';

const IMAGE_LOAD_TIMEOUT_MS = 8_000;

const sizeOf = (element, type) => {
  const width = element.clientWidth || 1;
  // Without a box of its own, a code gets a usual shape.
  return [width, element.clientHeight || Math.round(type === 'qrcode' ? width : width / 3)];
};

// The HTML of a label can come with pictures in place of its codes. Only ours are sure to show the right value.
const drawnCodes = new WeakMap();

/** Draw the codes of a label at the size they have now, and return what went wrong with the first one that fails. */
const drawCodes = async (container, isCancelled) => {
  let problem = null;
  for (const el of container.querySelectorAll('.catlabel-code')) {
    const type = el.getAttribute('data-type');
    const value = el.getAttribute('data-value') || '';
    if (!value) el.replaceChildren();
    if (!value || (type !== 'barcode' && type !== 'qrcode')) continue;
    const [width, height] = sizeOf(el, type);
    const drawn = el.querySelector('img');
    const format = el.getAttribute('data-format') || 'code128';
    const content = JSON.stringify([type, value, format, width, height]);
    if (drawn && drawnCodes.get(drawn) === content) continue;
    try {
      const image = Object.assign(new Image(width, height), { alt: '' });
      image.style.flex = 'none';
      image.src = await renderCode(type, value, format, width, height);
      if (isCancelled?.()) return problem;
      el.replaceChildren(image);
      drawnCodes.set(image, content);
    } catch (error) {
      problem ??= new Error(`A label code could not be generated: ${error.message || error}`, { cause: error });
      el.textContent = '?';
    }
  }
  return problem;
};

const loadImages = (container) => Promise.all(Array.from(container.querySelectorAll('img'), (img) => {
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

export const processHtmlDynamicElements = async (container, isCancelled) => {
  const remote = Array.from(container.querySelectorAll('img')).find(({ src }) => isRemoteImage(src));
  if (remote) throw new Error(REMOTE_IMAGE);
  // One broken code must not keep the rest of the label from being laid out.
  let problem = await drawCodes(container, isCancelled);
  await loadImages(container);
  if (isCancelled?.()) return;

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

  // The text may have moved the codes or changed their size.
  problem ??= await drawCodes(container, isCancelled);
  await loadImages(container);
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
