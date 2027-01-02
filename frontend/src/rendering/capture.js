import { toSvg } from 'html-to-image';
import { loadRenderImage } from './readiness';

/** Turn an element of the page into a picture of this many dots. */
export const pictureOf = async (element, width, height, signal) => (
  loadRenderImage(await toSvg(element, { width, height, style: { position: 'static' } }), signal)
);

/** Put the layers of a label on white paper and return it as a PNG, dot for dot. */
export const drawLabel = (width, height, layers) => {
  const canvas = Object.assign(document.createElement('canvas'), { width, height });
  const context = canvas.getContext('2d');
  context.fillStyle = 'white'; context.fillRect(0, 0, width, height);
  for (const layer of layers) context.drawImage(layer, 0, 0, width, height);
  return canvas.toDataURL('image/png');
};
