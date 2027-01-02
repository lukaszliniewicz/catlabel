import { useCallback, useEffect, useRef, useState } from 'react';

/** Open and close a small list. Escape closes only the list, not the panel around it, and goes back to its button. */
export function usePopover() {
  const [isOpen, setIsOpen] = useState(false);
  const ref = useRef(null);
  const close = useCallback(() => {
    setIsOpen(false);
    ref.current?.querySelector('[aria-expanded]')?.focus();
  }, []);
  useEffect(() => {
    if (!isOpen) return undefined;
    const press = event => { if (!ref.current?.contains(event.target)) setIsOpen(false); };
    const key = event => {
      if (event.key !== 'Escape') return;
      // A dialog that opened over the list closes first.
      const dialog = event.target.closest?.('[aria-modal="true"]');
      if (dialog && !dialog.contains(ref.current)) return;
      event.stopPropagation();
      close();
    };
    document.addEventListener('pointerdown', press);
    document.addEventListener('keydown', key, true);
    return () => {
      document.removeEventListener('pointerdown', press);
      document.removeEventListener('keydown', key, true);
    };
  }, [isOpen, close]);
  return { ref, isOpen, setIsOpen, close };
}
