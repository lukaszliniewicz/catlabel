import React, { useId } from 'react';
import { createPortal } from 'react-dom';
import { X } from 'lucide-react';
import { useDialogAccessibility } from '../utils/useDialogAccessibility';
import { labelClass } from './styles';

/** A label that belongs to the control inside it. */
export function Field({ label, className = '', children }) {
  return <label className={`block ${className}`}><span className={labelClass}>{label}</span>{children}</label>;
}

/** A modal dialog over the whole app. With `onSubmit` it is a form, so Enter confirms it. */
export default function Dialog({ title, onClose, onSubmit, footer, width = 'max-w-md', isBusy = false, children }) {
  const id = useId();
  const ref = useDialogAccessibility(isBusy ? null : onClose);
  const Panel = onSubmit ? 'form' : 'section';
  const submit = event => {
    event.preventDefault();
    event.stopPropagation(); // React also passes events to the dialog that opened this one.
    if (!isBusy) onSubmit();
  };
  return createPortal(<div className="fixed inset-0 z-100 flex items-center justify-center bg-black/60 p-4">
    <Panel ref={ref} role="dialog" aria-modal="true" aria-labelledby={id} tabIndex={-1} onSubmit={onSubmit && submit}
      className={`flex max-h-[90dvh] w-full ${width} flex-col rounded-lg border border-neutral-300 bg-white text-neutral-900 shadow-xl dark:border-neutral-700 dark:bg-neutral-950 dark:text-white`}>
      <header className="flex shrink-0 items-center justify-between gap-4 py-3 pl-6 pr-3">
        <h2 id={id} className="text-lg font-semibold">{title}</h2>
        <button type="button" disabled={isBusy} onClick={onClose} aria-label="Close" className="grid size-11 place-items-center text-neutral-600 hover:text-neutral-900 disabled:opacity-50 dark:text-neutral-300 dark:hover:text-white"><X size={20} /></button>
      </header>
      <div data-dialog-body className="min-h-0 flex-1 space-y-4 overflow-y-auto px-6 pb-6 pt-1">{children}</div>
      {footer && <footer className="flex shrink-0 flex-wrap justify-end gap-3 border-t border-neutral-200 px-6 py-4 dark:border-neutral-800">{footer}</footer>}
    </Panel>
  </div>, document.body);
}
