import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { applyVars, applyVarsToHtml } from './variables';
import { buildLabelTemplateMarkup } from './templates';

beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date(2027, 0, 30, 9, 5)); });
afterEach(() => vi.useRealTimers());

test('dates and times are those of the moment, in the format asked for', () => {
  expect(applyVars('{{ $date }} {{$date+3}} {{ $date-30 }} {{ $time }}', {})).toBe('2027-01-30 2027-02-02 2026-12-31 09:05');
  expect(applyVars('{{ $date+3 | DD/MM/YYYY }} {{ $date | D }}', {})).toBe('02/02/2027 D');
  expect(applyVars('{{ $dates }} {{ $date+x }}', {})).toBe('{{ $dates }} {{ $date+x }}');
});

test('a row may hold a live date, and a name without a value stays visible', () => {
  expect(applyVars('{{ best }} {{ other }}', { best: 'by {{ $date+1 }}' })).toBe('by 2027-01-31 {{ other }}');
  expect(applyVars('{{ name }}', {})).toBe('{{ name }}');
  expect(applyVars('{{ name }}|', { name: null })).toBe('|');
  expect(applyVars('{{ toString }}', {}), 'only the names of the row count').toBe('{{ toString }}');
});

test('values stay text in HTML, in an attribute as well', () => {
  const record = { size: '1/2" <M> $& & co', address: 'Tea Ltd\nLeith' };
  const html = applyVarsToHtml('<i title="a > b" data-value="{{ size }}">{{ size }}</i><p>{{ address }}</p>', record);
  const box = document.createElement('div'); box.innerHTML = html;
  expect(box.querySelector('i').dataset.value).toBe(record.size);
  expect(box.querySelector('i').textContent).toBe(record.size);
  expect(box.querySelector('p').innerHTML).toBe('Tea Ltd<br>Leith');
  box.innerHTML = applyVarsToHtml('<i data-value="{{ address }}"></i>', record);
  expect(box.querySelector('i').dataset.value, 'a code keeps its line break').toBe(record.address);
});

test('templates keep their variables and dates for the moment of printing', () => {
  const markup = params => buildLabelTemplateMarkup({ template_id: 'title_subtitle', params });
  expect(markup({ title: 'Use by {{ $date+7 }}', subtitle: '{{ name }} $& "1"' })).toContain('Use by {{ $date+7 }}');
  expect(markup({ title: 'x', subtitle: '{{ name }} $& "1"' })).toContain('{{ name }} $&amp; &quot;1&quot;');
});
