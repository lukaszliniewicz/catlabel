import React from 'react';
import { useStore } from '../store';
import Dialog from './Dialog';
import PrinterChooser from './PrinterChooser';
import { primaryButton } from './styles';

/** Ask for the printer once. Everything else can wait until it is needed. */
export default function OnboardingWizard() {
  const { completeOnboarding, clearApiError } = useStore.getState();
  // This window covers the message of the editor, so errors appear in it.
  const error = useStore(state => state.apiError);
  return <Dialog title="Welcome to CatLabel" onClose={completeOnboarding} footer={
    <button type="button" data-dialog-initial-focus onClick={completeOnboarding} className={primaryButton}>Start designing</button>
  }>
    <p className="text-sm leading-relaxed">Switch your label printer on and find it, so that your labels have the right width. You can also do this later, next to Print.</p>
    {error && <div role="alert" className="flex items-start justify-between gap-3 border-l-2 border-red-500 pl-3 text-sm">
      <p className="whitespace-pre-line">{error}</p>
      <button type="button" onClick={clearApiError} aria-label="Dismiss error" className="font-bold">×</button>
    </div>}
    <PrinterChooser />
  </Dialog>;
}
