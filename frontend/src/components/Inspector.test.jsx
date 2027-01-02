import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { textOf } from '../domain/itemText';
import { TEMPLATE_METADATA } from '../domain/templates';
import { useStore } from '../store';
import Inspector from './Inspector';

const iconFixture = vi.hoisted(() => ({ select: null }));
// There is no canvas to measure text on.
vi.mock('../rendering/textFit', () => ({ fitTexts: items => items, forgetMeasurements: () => {} }));
vi.mock('./IconPicker', () => ({ default: props => { iconFixture.select = props.onSelect; return <div>Icon fixture</div>; } }));

let root, container;
const original = useStore.getState();
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  container = document.body.appendChild(document.createElement('div')); root = createRoot(container);
  useStore.setState({ ...original, layout: 'wide', items: [], selectedId: null, selectedIds: [], currentPage: 0, currentDpi: 203, canvasWidth: 400, canvasHeight: 200 }, true);
});
afterEach(async () => { await act(() => root.unmount()); container.remove(); vi.restoreAllMocks(); useStore.setState(original, true); });

const show = item => {
  if (item) useStore.setState({ items: [{ id: 'one', x: 0, y: 0, ...item }], selectedId: 'one', selectedIds: ['one'] });
  return act(() => root.render(<Inspector />));
};
const title = () => container.querySelector('h2').textContent;
const button = name => [...container.querySelectorAll('button')].find(({ textContent }) => textContent === name);
const press = name => act(async () => button(name).click());
const field = name => [...container.querySelectorAll('input, select, textarea')].find(({ labels }) => labels?.[0]?.textContent.startsWith(name));
const one = () => useStore.getState().items[0];

test('the panel follows the selection, and the way back to the label is one press', async () => {
  await show({ type: 'text', text: 'Tea', size: 12, width: 100 });
  expect(title()).toBe('Text');
  expect(field('Content').value).toBe('Tea');
  await press('Label settings');
  expect(title()).toBe('Label');
  expect(field('Height').value).toBe('25');
  await act(() => container.querySelector('[role=toolbar] button').click());
  expect(title()).toBe('Text');
});

test('on a small window the panel opens on request', async () => {
  useStore.setState({ layout: 'small' });
  await show({ type: 'text', text: 'Tea', size: 12, width: 100 });
  expect(container.textContent).toBe('');
  await act(() => useStore.getState().toggleInspector());
  expect(title()).toBe('Text');
  await act(() => container.querySelector('[aria-label=Close]').click());
  expect(container.textContent).toBe('');
});

test.each(['label', 'template', 'text', 'icon_text', 'group', 'html', 'image', 'shape', 'qrcode', 'barcode', 'cut_line_indicator'])('every setting of a %s has a name', async kind => {
  if (kind === 'template') useStore.setState({ pageLayouts: [{ pageIndex: 0, htmlContent: '', activeTemplate: { id: TEMPLATE_METADATA[0].id, params: {} } }] });
  await show(['label', 'template'].includes(kind) ? null : { type: kind, width: 100, height: 100, text: 'Fixture', data: '123', size: 12, icon_x: 0, icon_y: 0, text_x: 0, text_y: 0 });
  const fields = [...container.querySelectorAll('input, select, textarea')];
  expect(fields.length).toBeGreaterThan(2);
  for (const input of fields) expect(Boolean(input.getAttribute('aria-label') || input.labels?.length), input.outerHTML).toBe(true);
  for (const label of container.querySelectorAll('label[for]')) expect(label.control, label.outerHTML).not.toBeNull();
});

test('the width and height of a label and the direction of its text can be typed and chosen', async () => {
  await show();
  const width = field('Width');
  await act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(width, '30');
    width.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText' }));
  });
  await act(() => width.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })));
  const { canvasWidth, getMmToPx } = useStore.getState();
  expect(canvasWidth).toBe(getMmToPx(30));
  await act(() => field('Along the roll').click());
  expect(useStore.getState()).toMatchObject({ isRotated: true, canvasWidth: 200, canvasHeight: canvasWidth });
});

test('the width of the printer stands beside the size of the label, with a warning if it is exceeded', async () => {
  useStore.setState({ selectedPrinterInfo: { name: 'D11', width_px: 96, media_type: 'pre-cut', dpi: 203 } });
  await show();
  expect(container.textContent).toContain('D11 prints 12 mm across the roll.');
  expect(container.textContent).toContain('It will shrink to 24% of its size.');
});

test('a design made for a roll does not keep its strips on labels that are already cut', async () => {
  useStore.setState({ splitMode: true, selectedPrinterInfo: { name: 'D11', width_px: 96, media_type: 'pre-cut', dpi: 203 } });
  await show();
  expect(useStore.getState().splitMode).toBe(false);
  expect(field('Print in strips').disabled).toBe(true);
});

test('background HTML of a template can be read, and edited once it is detached', async () => {
  useStore.setState({ pageLayouts: [{ pageIndex: 0, htmlContent: '<b>Tea</b>', activeTemplate: { id: TEMPLATE_METADATA[0].id, params: {} } }] });
  await show();
  expect(field('Background HTML').readOnly).toBe(true);
  await press('Edit as HTML');
  expect(useStore.getState().pageLayouts[0]).toMatchObject({ htmlContent: '<b>Tea</b>', activeTemplate: null });
  expect(field('Background HTML').readOnly).toBe(false);
});

test('tidying up HTML cannot overwrite a newer edit', async () => {
  useStore.setState({ pageLayouts: [{ pageIndex: 0, htmlContent: '<div>Old</div>', activeTemplate: null }] });
  await show();
  await act(() => { button('Tidy up').click(); useStore.getState().setHtmlContent('<div>Newer edit</div>'); });
  await vi.waitFor(() => expect(useStore.getState().apiError).toContain('Your latest edits were kept'));
  expect(useStore.getState().pageLayouts[0].htmlContent).toBe('<div>Newer edit</div>');
});

test('tidying up HTML cannot reach another label with the same HTML', async () => {
  const layout = pageIndex => ({ pageIndex, htmlContent: '<b>Tea</b><i>Mint</i>', activeTemplate: null });
  useStore.setState({ pageLayouts: [layout(0), layout(1)], currentPage: 0 });
  await show();
  await act(async () => { button('Tidy up').click(); useStore.getState().setCurrentPage(1); });
  await vi.waitFor(() => expect(useStore.getState().apiError).toContain('The design changed'));
  expect(useStore.getState().pageLayouts).toEqual([layout(0), layout(1)]);
});

test('an icon chosen for one design cannot change another', async () => {
  await show({ type: 'icon_text', text: 'Original', icon_src: 'old', size: 12, icon_x: 0, icon_y: 0, text_x: 0, text_y: 0 });
  await press('Change icon');
  const { select } = iconFixture;
  await act(() => select('new'));
  expect(one().icon_src).toBe('new');
  await press('Change icon');
  const late = iconFixture.select;
  await act(() => useStore.getState().hydrateCanvasState({ document_version: 1, dpi: 203, width: 200, height: 100, items: [{ id: 'one', type: 'icon_text', icon_src: 'another design' }] }, { resetHistory: true }));
  await act(() => late('stale icon'));
  expect(one().icon_src).toBe('another design');
});

test('sizes in percent become dots when a design is opened', async () => {
  useStore.getState().hydrateCanvasState({ document_version: 1, dpi: 203, width: 400, height: 200,
    items: [{ id: 'one', type: 'image', width: '50%', height: '25%', x: '10%', y: '20%' }] }, { resetHistory: true });
  useStore.setState({ selectedId: 'one', selectedIds: ['one'] });
  await show();
  expect(one()).toMatchObject({ x: 40, y: 40, width: 200, height: 50 });
  expect(Number(field('Width').value)).toBe(Number(useStore.getState().getPxToMm(200)));
  await press('Centre');
  expect(one()).toMatchObject({ x: 100, y: 75, width: 200, height: 50 });
});

test('dragging the size of a QR code keeps it square and makes one step', async () => {
  await show({ type: 'qrcode', width: 20, height: 20, data: 'fixture' });
  const revision = useStore.getState().documentRevision;
  const [label] = field('Size').labels;
  const pointer = (type, clientX) => label.dispatchEvent(Object.assign(new Event(type, { bubbles: true }), { pointerId: 7, clientX, pointerType: 'touch' }));
  await act(() => { pointer('pointerdown', 100); pointer('pointermove', 110); pointer('pointerup', 110); });
  expect(one().width).toBe(one().height);
  expect(one().width).toBeGreaterThan(20);
  expect(useStore.getState().documentRevision).toBe(revision + 1);
});

test('a text box has a height, and a font size of its own ends fitting', async () => {
  await show({ type: 'text', text: 'Tea', size: 12, width: 100, height: 40, fit_to_width: true });
  expect(field('Height').value).toBe('5');
  await act(() => field('Font size').dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true })));
  expect(one()).toMatchObject({ size: 12.5, fit_to_width: false });
});

test('the number of a barcode goes below its bars, which make room at the edge of the label', async () => {
  await show({ type: 'barcode', barcode_type: 'ean13', data: '590123412345', y: 120, width: 200, height: 80 });
  await press('Add the number below');
  const [bars, text] = useStore.getState().items;
  expect(bars).toMatchObject({ y: 120, height: 60 });
  expect(text).toMatchObject({ type: 'text', text: '5901234123457', x: 0, y: 180, width: 200, height: 20 });
  expect(title()).toBe('Text');
});

test('the number below a barcode of each row ends with its check digit', async () => {
  await show({ type: 'barcode', barcode_type: 'ean13', data: '{{ sku }}', width: 200, height: 80 });
  await press('Add the number below');
  const text = useStore.getState().items[1];
  expect(textOf(text, { sku: '590123412345' })).toBe('5901234123457');
  expect(textOf(text, { sku: '4006381333931' })).toBe('4006381333931');
  expect(textOf({ type: 'text', text: '590123412345' })).toBe('590123412345');
});

test('another default font shows at once for an element without a font of its own', async () => {
  useStore.setState({ fonts: [{ id: 1, name: 'Roboto.ttf' }, { id: 2, name: 'Oswald.ttf' }], settings: { ...useStore.getState().settings, default_font: 'Roboto.ttf' } });
  await show({ type: 'text', text: 'Tea', size: 12, width: 100 });
  expect(field('Font').value).toBe('Roboto.ttf');
  await act(() => useStore.setState({ settings: { ...useStore.getState().settings, default_font: 'Oswald.ttf' } }));
  expect(field('Font').value).toBe('Oswald.ttf');
});

test('an object chosen from the list is brought into view', async () => {
  await show({ type: 'text', text: 'Tea', size: 12, width: 100 });
  const before = useStore.getState().revealCount;
  await act(() => container.querySelector('[role=toolbar] button').click());
  expect(useStore.getState().revealCount).toBe(before + 1);
});

test('the header of an old jar label stays and can be changed', async () => {
  const params = { title: 'Salt', style: 'jar_farmhouse', show_header: true, header_text: 'From Leith' };
  useStore.getState().hydrateCanvasState({ document_version: 1, dpi: 203, width: 384, height: 200, items: [], pageLayouts: [{ pageIndex: 0, htmlContent: '', activeTemplate: { id: 'spice_jar', params } }] });
  const html = () => useStore.getState().pageLayouts[0].htmlContent;
  expect(html()).toContain('From Leith');
  await show();
  expect(field('Top header text').value).toBe('From Leith');
  await act(() => field('Include top header').click());
  expect(html()).not.toContain('From Leith');
  await act(() => useStore.getState().hydrateCanvasState({ document_version: 1, dpi: 203, width: 384, height: 200, items: [], pageLayouts: [{ pageIndex: 0, htmlContent: '', activeTemplate: { id: 'spice_jar', params: { title: 'Salt' } } }] }));
  expect(field('Top header text')).toBeUndefined();
});

test('several selected objects are arranged and deleted together', async () => {
  const box = (id, x, y) => ({ id, type: 'shape', shapeType: 'rect', x, y, width: 20, height: 20 });
  useStore.setState({ items: [box('a', 0, 0), box('b', 30, 10), box('c', 100, 50)], selectedId: 'c', selectedIds: ['a', 'b', 'c'] });
  await show();
  expect(title()).toBe('3 objects');
  expect(field('X'), 'one position cannot stand for three').toBeUndefined();
  await press('Across');
  expect(useStore.getState().items.map(({ x }) => x)).toEqual([0, 50, 100]);
  await press('Top');
  expect(useStore.getState().items.map(({ y }) => y)).toEqual([0, 0, 0]);
  await press('Delete all 3');
  expect(useStore.getState().items).toEqual([]);
});

test('the panel can be resized by pointer and keyboard, as far as the label keeps its room', async () => {
  const resizeWindow = width => act(() => { window.innerWidth = width; window.dispatchEvent(new Event('resize')); });
  const usual = window.innerWidth;
  await resizeWindow(1440);
  await show();
  const separator = container.querySelector('[role=separator]');
  const width = () => separator.getAttribute('aria-valuenow');
  const pointer = (type, clientX) => act(() => separator.dispatchEvent(Object.assign(new Event(type, { bubbles: true, cancelable: true }), { pointerId: 4, clientX, pointerType: 'touch' })));
  await pointer('pointerdown', 100); await pointer('pointermove', 300);
  expect(width()).toBe('280');
  await pointer('pointercancel', 300); await pointer('pointermove', 0);
  expect(width()).toBe('280');
  await act(() => separator.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true, cancelable: true })));
  expect(Number(width())).toBeGreaterThan(280);
  await pointer('pointerdown', 900); await pointer('pointermove', 0);
  expect(width()).toBe('480');
  await resizeWindow(1280);
  expect(width()).toBe('400');
  await resizeWindow(1440);
  expect(width()).toBe('480');
  await resizeWindow(usual);
});
