import React from 'react';
import { inputClass } from './styles';

/** A search field. Escape empties it first, and only closes the dialog around it when it is empty. */
export default function SearchInput({ value, onChange, ...input }) {
  return <input type="search" value={value} onChange={event => onChange(event.target.value)} className={inputClass} {...input}
    onKeyDown={event => {
      if (event.key !== 'Escape' || !value) return;
      event.preventDefault();
      event.stopPropagation();
      onChange('');
    }} />;
}
