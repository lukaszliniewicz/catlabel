import React from 'react';
import { headingClass } from './styles';

/** A group of settings with a heading, or folded away until it is needed. */
export default function SettingsSection({ title, isFolded = false, children }) {
  if (!isFolded) return <section className="space-y-3"><h3 className={headingClass}>{title}</h3>{children}</section>;
  return <details className="border-t border-neutral-200 dark:border-neutral-800">
    <summary className={`${headingClass} min-h-11 cursor-pointer content-center`}>{title}</summary>
    <div className="space-y-4 pb-4 pt-1">{children}</div>
  </details>;
}
