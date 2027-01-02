import React, { useEffect, useId, useRef, useState } from 'react';
import { useStore } from '../store';
import { shortcutLetter } from '../utils/canvasShortcuts';

/** Browsers report a click on the field's own small arrows without a typing action. */
const isTyping = event => Boolean(event.nativeEvent.inputType) && event.nativeEvent.inputType !== 'insertReplacementText';

/** Hold what is typed until Enter, blur or removal, so an unfinished number never reaches the label. */
export function NumberField({ value, onCommit, onStep, onLeave, min = -Infinity, max = Infinity, step = 1, ...input }) {
  const session = useStore(state => state.documentSessionId);
  const [typing, setTyping] = useState(null);
  // A number typed for one design must not end up in the next one.
  const draft = typing?.session === session ? typing.text : null;
  const setDraft = text => setTyping(text === null ? null : { text, session });
  const commit = text => {
    setDraft(null);
    const typed = Number.parseFloat(text);
    if (!Number.isFinite(typed)) return;
    const next = Math.max(min, Math.min(max, typed));
    if (next !== value) onCommit(next);
  };
  const stepBy = onStep || ((direction, typed) => commit((typed ?? value) + direction * step));

  // Selecting another element removes this field before it can blur.
  const commitDraft = useRef(null);
  useEffect(() => {
    commitDraft.current = () => {
      if (draft !== null && useStore.getState().documentSessionId === session) commit(draft);
    };
  });
  useEffect(() => () => commitDraft.current(), []);

  return <input {...input} type="number" step={step}
    min={Number.isFinite(min) ? min : undefined} max={Number.isFinite(max) ? max : undefined}
    value={draft ?? value}
    onChange={event => (isTyping(event) ? setDraft : commit)(event.target.value)}
    onBlur={() => { commitDraft.current(); onLeave?.(); }}
    onKeyDown={event => {
      if (event.key === 'Enter' || shortcutLetter(event) === 's') commitDraft.current();
      else if (event.key === 'Escape' && draft !== null) { event.stopPropagation(); setDraft(null); }
      else if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
        event.preventDefault();
        const typed = Number.parseFloat(draft);
        setDraft(null);
        stepBy((event.key === 'ArrowUp' ? 1 : -1) * (event.shiftKey ? 10 : 1), Number.isFinite(typed) ? typed : undefined);
      }
    }} />;
}

function NumericInput({ name, value, onChange, label, disabled = false, min = 0, step = 0.5, arrowStep = step, dragMultiplier = 0.5, toModel = value => value, displayValue = value }) {
  const id = useId();
  const drag = useRef(null);
  const steps = useRef(null);
  // Sizes that were scaled to another resolution have many decimals. They stay exact until somebody edits them.
  const numericValue = Math.round(Number(displayValue) * 100) / 100;
  const report = (next, handler = onChange) => handler({ target: { name, value: next, type: 'number' } });
  const stepBy = (direction, typed) => {
    const from = typed === undefined ? Number(value) || 0 : toModel(typed);
    // One handler serves a whole run of steps, as it does for a drag. Starting every
    // step from the last rounded size would bend an image's proportions.
    if (steps.current?.value !== from) steps.current = { handler: onChange };
    steps.current.value = Math.max(toModel(min), Number((from + direction * arrowStep).toFixed(4)));
    report(steps.current.value, steps.current.handler);
  };
  const endDrag = event => {
    if (drag.current?.pointerId !== event.pointerId) return;
    drag.current = null;
    if (event.currentTarget.hasPointerCapture?.(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
  };
  return <div className="min-w-0 flex-1">
    <label htmlFor={id} className={`mb-1.5 flex min-h-6 items-center text-xs font-medium ${disabled ? 'text-neutral-500' : 'cursor-ew-resize text-neutral-600 dark:text-neutral-300 hover:text-blue-600'}`}
      style={{ touchAction: disabled ? 'auto' : 'none' }} title={disabled ? 'Locked' : 'Drag left/right to adjust; type or use arrow keys in the field'}
      onPointerDown={event => {
        if (disabled || (event.pointerType === 'mouse' && event.button !== 0)) return;
        drag.current = { pointerId: event.pointerId, x: event.clientX, value: Number.isFinite(numericValue) ? numericValue : 0, handler: onChange };
        event.currentTarget.setPointerCapture?.(event.pointerId);
      }}
      onPointerMove={event => {
        const start = drag.current;
        if (!start || start.pointerId !== event.pointerId) return;
        const factor = 1 / step;
        const next = Math.max(min, Math.round((start.value + (event.clientX - start.x) * dragMultiplier) * factor) / factor);
        report(toModel(next), start.handler);
      }} onPointerUp={endDrag} onPointerCancel={endDrag} onLostPointerCapture={() => { drag.current = null; }}>
      {label}<span aria-hidden="true" className="ml-1">{disabled ? '🔒' : '⇹'}</span>
    </label>
    <NumberField id={id} name={name} disabled={disabled} min={min} step={step}
      value={Number.isFinite(numericValue) ? numericValue : ''}
      onCommit={next => report(toModel(next))} onStep={stepBy} onLeave={() => { steps.current = null; }}
      className="min-h-11 w-full border border-neutral-400 bg-transparent p-2 text-sm text-neutral-900 focus:border-blue-600 focus:outline-2 focus:outline-blue-600 disabled:opacity-60 dark:border-neutral-600 dark:text-white" />
  </div>;
}

export function MmScrubberInput(props) {
  const getPxToMm = useStore(state => state.getPxToMm);
  const getMmToPx = useStore(state => state.getMmToPx);
  return <NumericInput {...props} label={`${props.label} (mm)`} step={0.1} arrowStep={1} displayValue={Number(getPxToMm(props.value))} toModel={getMmToPx} />;
}

export function ScrubberInput(props) { return <NumericInput {...props} />; }
