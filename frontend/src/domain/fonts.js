const SYSTEM_FONT = 'Arial';

/** The name that the font in a file goes by. Quotes, commas and backslashes would end it in CSS. */
export const fontName = (file) => String(file || SYSTEM_FONT).replace(/\.(ttf|otf|ttc|woff2?)$/i, '').replace(/["',\\]/g, '').trim() || SYSTEM_FONT;

/** The font of an element for CSS and Konva. Other names than plain words only work in quotes. */
export const fontFamily = (file, defaultFont) => `"${fontName(file || defaultFont)}"`;

/** Declare the uploaded fonts to the browser, which loads each one when it is first used. */
export const fontFaces = (fonts) => fonts.flatMap((font) => {
  const { name, file_path: path } = font || {};
  if (typeof name !== 'string' || typeof path !== 'string') return [];
  const segments = path.replace(/\\/g, '/').split('/').filter(Boolean);
  if (!segments.length || segments.includes('..')) return [];
  return [`@font-face { font-family: ${fontFamily(name)}; src: url("/${segments.map(encodeURIComponent).join('/')}"); }`];
}).join('\n');
