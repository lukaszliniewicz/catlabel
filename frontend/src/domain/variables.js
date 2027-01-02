const TAG = /{{\s*([^{}]*?)\s*}}/g;
const LIVE = /^\$(?:(time)|date([+-]\d{1,5})?(?:\s*\|\s*([-YMD/. ]+))?)$/;
// A piece of HTML between < and >, where a quoted value may hold either of them.
const MARKUP = /<(?:[^<>"']|"[^"]*"|'[^']*')*>/g;

/** List the {{ names }} in a text. Names starting with $ are built in, such as {{ $date }}. */
export const findVariables = (text) => (
  Array.from(String(text ?? '').matchAll(/{{\s*([^{}$\s][^{}]*?)\s*}}/g), ([, name]) => name)
);

const twoDigits = (number) => String(number).padStart(2, '0');

export const formatDate = (date, format = 'YYYY-MM-DD') => format
  .replace(/YYYY/g, () => date.getFullYear())
  .replace(/MM/g, () => twoDigits(date.getMonth() + 1))
  .replace(/DD/g, () => twoDigits(date.getDate()));

/** Work out {{ $date }}, {{ $date+7 }}, {{ $date | DD/MM/YYYY }} and {{ $time }}. */
const liveValue = (name) => {
  const match = name.match(LIVE);
  if (!match) return undefined;
  const [, isTime, days, format] = match;
  const now = new Date();
  if (isTime) return `${twoDigits(now.getHours())}:${twoDigits(now.getMinutes())}`;
  now.setDate(now.getDate() + Number(days || 0));
  return formatDate(now, format);
};

const valueOf = (name, record) => {
  if (!record || !Object.hasOwn(record, name)) return liveValue(name);
  // A row may hold a live date as well.
  return String(record[name] ?? '').replace(TAG, (tag, inner) => liveValue(inner) ?? tag);
};

/** Fill in the variables of a text. Unknown ones stay as they are. */
export const applyVars = (text, record) => (
  text ? String(text).replace(TAG, (tag, name) => valueOf(name, record) ?? tag) : text
);

const escapeHtml = (value = '') => String(value)
  .replace(/&/g, '&amp;')
  .replace(/</g, '&lt;')
  .replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;')
  .replace(/'/g, '&#39;');

/** Write a text as HTML that shows it with its line breaks. */
export const textToHtml = (value = '') => escapeHtml(value).replace(/\n/g, '<br />');

/** Fill in the variables of HTML so that a value always stays text, even one like 1/2" or <M>. */
export const applyVarsToHtml = (html, record) => {
  if (!html) return html;
  const fill = (part, write) => part.replace(TAG, (tag, name) => {
    const value = valueOf(name, record);
    return value === undefined ? tag : write(value);
  });
  let result = '', end = 0;
  for (const { 0: markup, index } of String(html).matchAll(MARKUP)) {
    result += fill(html.slice(end, index), textToHtml) + fill(markup, escapeHtml);
    end = index + markup.length;
  }
  return result + fill(html.slice(end), textToHtml);
};
