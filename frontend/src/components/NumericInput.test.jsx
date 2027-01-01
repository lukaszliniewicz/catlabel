import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { beforeEach, afterEach, expect, test, vi } from 'vitest';
import { MmScrubberInput, ScrubberInput } from './NumericInput';
import { useStore } from '../store';
import { buildElementChange } from '../domain/elementEditing';
let root, container;
const original = useStore.getState();
beforeEach(() => { globalThis.IS_REACT_ACT_ENVIRONMENT = true; container = document.createElement('div'); document.body.append(container); root = createRoot(container); });
afterEach(async () => { await act(() => root.unmount()); container.remove(); useStore.setState(original, true); });
const pointer = (type, values) => {
  const event = new Event(type, { bubbles: true });
  Object.assign(event, { pointerType: 'touch', pointerId: 1, button: 0, ...values });
  return act(() => container.querySelector('label').dispatchEvent(event));
};
const setValue = (value, inputType) => {
  const input = container.querySelector('input');
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, value);
  return act(() => input.dispatchEvent(new InputEvent('input', { bubbles: true, inputType })));
};
const type = value => setValue(value, 'insertText');
const press = (key, options) => act(() => container.querySelector('input').dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...options })));
const leave = () => act(() => container.querySelector('input').dispatchEvent(new FocusEvent('focusout', { bubbles: true })));
const values = change => change.mock.calls.map(([event]) => event.target.value);
/** Show the field as the panel does: every reported value comes back as the new one. */
function Controlled({ Field = ScrubberInput, initial = 10, onChange, ...props }) {
  const [value, setValue] = React.useState(initial);
  return <Field name="size" label="Size" {...props} value={value} onChange={event => { onChange(event); setValue(event.target.value); }} />;
}
const show = props => act(() => root.render(<Controlled {...props} />));

test('numeric controls associate labels and preserve mm-to-pixel conversion', async () => {
  useStore.setState({ currentDpi: 203 });
  const change = vi.fn();
  await act(() => root.render(<MmScrubberInput name="width" label="Paper width" value={203} onChange={change} />));
  const input = container.querySelector('input');
  expect(input.labels[0].textContent).toContain('Paper width (mm)');
  expect(input.value).toBe('25.4');
  await type('12.7'); await press('Enter');
  expect(change.mock.calls[0][0].target).toEqual({ name: 'width', type: 'number', value: useStore.getState().getMmToPx(12.7) });
});
test('typing reaches the label once, on Enter or on leaving the field', async () => {
  const change = vi.fn(); await show({ onChange: change });
  await type(''); await type('2'); await type('25');
  expect(change).not.toHaveBeenCalled();
  await press('Enter'); await leave();
  expect(values(change)).toEqual([25]);
  await type('30'); await leave();
  expect(values(change)).toEqual([25, 30]);
});
test('Escape, an empty field and an unchanged number leave the label alone', async () => {
  const change = vi.fn(); await show({ onChange: change });
  await type('99'); await press('Escape');
  expect(container.querySelector('input').value).toBe('10');
  await type(''); await leave();
  expect(container.querySelector('input').value).toBe('10');
  await type('10'); await leave();
  expect(change).not.toHaveBeenCalled();
});
test('a field that disappears hands its number to the element it belonged to', async () => {
  const first = vi.fn(), second = vi.fn();
  await act(() => root.render(<ScrubberInput key="first" name="size" label="Size" value={10} onChange={first} />));
  await type('25');
  await act(() => root.render(<ScrubberInput key="second" name="size" label="Size" value={40} onChange={second} />));
  expect(values(first)).toEqual([25]); expect(second).not.toHaveBeenCalled();
  expect(container.querySelector('input').value).toBe('40');
});
test('a number typed for one design never reaches the next one', async () => {
  const change = vi.fn(); await show({ onChange: change });
  const openAnother = () => useStore.getState().hydrateCanvasState({ items: [] }, { resetHistory: true });
  await type('25'); await act(openAnother);
  expect(container.querySelector('input').value).toBe('10');
  await leave(); await type('30');
  await act(() => { openAnother(); root.render(null); });
  expect(change).not.toHaveBeenCalled();
});
test('sizes stop at zero while positions may be negative', async () => {
  const size = vi.fn(); await show({ onChange: size });
  await type('-5'); await press('Enter'); expect(values(size)).toEqual([0]);
  await act(() => root.render(null));
  const position = vi.fn(); await show({ onChange: position, min: -Infinity, initial: 1 });
  await type('-5'); await press('Enter'); expect(values(position)).toEqual([-5]);
  await pointer('pointerdown', { clientX: 20 }); await pointer('pointermove', { clientX: 10 });
  expect(values(position)).toEqual([-5, -10]);
});
test('arrow keys move by one printer dot, or ten with Shift', async () => {
  useStore.setState({ currentDpi: 300 });
  const change = vi.fn(); await show({ Field: MmScrubberInput, initial: 100, onChange: change });
  await press('ArrowUp'); await press('ArrowUp'); await press('ArrowDown', { shiftKey: true });
  expect(values(change)).toEqual([101, 102, 92]);
});
test('a new run of steps does not bring back what changed in between', async () => {
  function Paper({ width }) {
    const [height, setHeight] = React.useState(240);
    return <><ScrubberInput name="height" label="Height" step={1} value={height} onChange={event => { setHeight(event.target.value); report(width); }} /></>;
  }
  const report = vi.fn();
  await act(() => root.render(<Paper width={320} />));
  await press('ArrowUp'); await press('ArrowDown'); await leave();
  await act(() => root.render(<Paper width={400} />));
  await press('ArrowUp');
  expect(report.mock.calls.map(([width]) => width)).toEqual([320, 320, 400]);
});
test("the field's own small arrows apply at once", async () => {
  const change = vi.fn(); await show({ onChange: change });
  await setValue('10.5', '');
  expect(values(change)).toEqual([10.5]);
});
test('steps and drags keep the proportions that they started from', async () => {
  const original = { type: 'image', width: 400, height: 20 };
  function ImageWidth() {
    const [item, setItem] = React.useState(original);
    return <><ScrubberInput name="width" label="Width" step={1} dragMultiplier={1} value={item.width}
      onChange={event => setItem({ ...item, ...buildElementChange(item, event.target, 1000, 1000) })} /><output>{item.height}</output></>;
  }
  await act(() => root.render(<ImageWidth />));
  for (let count = 0; count < 20; count += 1) await press('ArrowUp', { shiftKey: true });
  expect(container.querySelector('output').textContent).toBe('30');
  await pointer('pointerdown', { clientX: 0 });
  for (let x = -25; x >= -400; x -= 25) await pointer('pointermove', { clientX: x });
  expect(container.querySelector('output').textContent).toBe('10');
});
test('touch drag is pointer-owned, cancels cleanly and ignores another pointer', async () => {
  const change = vi.fn();
  await act(() => root.render(<ScrubberInput name="size" label="Text size" value={10} onChange={change} />));
  await pointer('pointerdown', { clientX: 10 });
  await pointer('pointermove', { clientX: 20, pointerId: 2 });
  expect(change).not.toHaveBeenCalled();
  await pointer('pointermove', { clientX: 20 });
  expect(change.mock.calls[0][0].target.value).toBe(15);
  await pointer('pointercancel', { clientX: 20 });
  await pointer('pointermove', { clientX: 30 });
  expect(change).toHaveBeenCalledOnce();
});
test('disabled controls cannot begin a scrub', async () => {
  const change = vi.fn();
  await act(() => root.render(<MmScrubberInput name="width" label="Width" value={203} disabled onChange={change} />));
  await pointer('pointerdown', { clientX: 10 }); await pointer('pointermove', { clientX: 20 });
  expect(change).not.toHaveBeenCalled();
  expect(container.querySelector('input').disabled).toBe(true);
});
