import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import Dialog, { Field } from './Dialog';

let root, container;
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
  vi.spyOn(window, 'requestAnimationFrame').mockImplementation(callback => { callback(); return 1; });
});
afterEach(async () => { await act(() => root.unmount()); container.remove(); vi.restoreAllMocks(); });
const render = element => act(() => root.render(element));
const dialogs = () => [...document.querySelectorAll('[role=dialog]')];

test('a form dialog starts in its first field, names it and submits once', async () => {
  const onSubmit = vi.fn();
  const view = isBusy => <Dialog title="Save design" isBusy={isBusy} onClose={vi.fn()} onSubmit={onSubmit} footer={<button>Save</button>}>
    <Field label="Name"><input /></Field>
  </Dialog>;
  await render(view(false));
  const [dialog] = dialogs();
  expect(document.getElementById(dialog.getAttribute('aria-labelledby')).textContent).toBe('Save design');
  expect(document.activeElement).toBe(dialog.querySelector('input'));
  expect(document.activeElement.labels[0].textContent).toBe('Name');
  await act(() => dialog.requestSubmit());
  expect(onSubmit).toHaveBeenCalledOnce();
  await render(view(true));
  await act(() => dialog.requestSubmit());
  expect(onSubmit).toHaveBeenCalledOnce();
});

test('submitting or closing an inner dialog leaves the outer one alone', async () => {
  const outer = { onClose: vi.fn(), onSubmit: vi.fn() };
  const inner = { onClose: vi.fn(), onSubmit: vi.fn() };
  await render(<Dialog title="Outer" {...outer} />);
  await render(<Dialog title="Outer" {...outer}><Dialog title="Inner" {...inner}>Text</Dialog></Dialog>);
  await act(() => dialogs().find(dialog => dialog.textContent.includes('Inner')).requestSubmit());
  await act(() => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })));
  expect(inner.onSubmit).toHaveBeenCalledOnce();
  expect(inner.onClose).toHaveBeenCalledOnce();
  expect(outer.onSubmit).not.toHaveBeenCalled();
  expect(outer.onClose).not.toHaveBeenCalled();
});
