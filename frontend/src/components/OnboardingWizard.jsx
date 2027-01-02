import React from 'react';
import { useStore } from '../store';
import Dialog from './Dialog';
import PrinterChooser from './PrinterChooser';
import { primaryButton } from './styles';

/** Ask for the printer once. Everything else can wait until it is needed. */
export default function OnboardingWizard() {
  const { completeOnboarding } = useStore.getState();
  return <Dialog title="Welcome to CatLabel" onClose={completeOnboarding} footer={
    <button type="button" data-dialog-initial-focus onClick={completeOnboarding} className={primaryButton}>Start designing</button>
  }>
    <p className="text-sm leading-relaxed">Switch your label printer on and find it, so that your labels have the right width. You can also do this later, next to Print.</p>
    <PrinterChooser />
  </Dialog>;
}
