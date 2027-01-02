import { describe, expect, test } from 'vitest';
import { applyVars } from '../domain/variables';
import {
  buildBatchMatrix,
  buildBatchSequence,
  decodeCsv,
  extractTemplateVariables,
  getPrintJobCount,
  getRenderPixelCount,
  matchColumns,
  parseCsvRecords,
  renameColumns
} from './batchData';

describe('batch data safety and parsing', () => {
  test('builds matrix products and rejects them before exceeding the limit', () => {
    expect(buildBatchMatrix({ color: 'red,blue', size: 's,m' })).toEqual([
      { color: 'red', size: 's' },
      { color: 'red', size: 'm' },
      { color: 'blue', size: 's' },
      { color: 'blue', size: 'm' }
    ]);
    expect(buildBatchMatrix({ color: 'red,blue', size: '' }, [{ color: 'old', size: 'L' }])).toEqual([
      { color: 'red', size: 'L' }, { color: 'blue', size: 'L' }
    ]);
    expect(buildBatchMatrix({ color: 'red', size: '' }, [{ size: 'L' }, { size: 'S' }])).toEqual([{ color: 'red', size: '' }]);
    expect(() => buildBatchMatrix({ a: '1,2,3', b: '1,2,3' }, [], 8)).toThrow(/safety limit/i);
  });

  test('builds descending padded sequences and caps their length', () => {
    expect(buildBatchSequence({ varName: 'id', start: 3, end: 1, prefix: 'A-', padding: 2 })).toEqual([
      { id: 'A-03' }, { id: 'A-02' }, { id: 'A-01' }
    ]);
    const numbered = end => ({ varName: 'id', start: 1, end });
    expect(buildBatchSequence(numbered(2), [{ owner: 'Ann', id: 'old' }])).toEqual([{ owner: 'Ann', id: '1' }, { owner: 'Ann', id: '2' }]);
    expect(buildBatchSequence(numbered(3), [{ owner: 'Ann' }, { owner: 'Bo' }])).toEqual([
      { owner: 'Ann', id: '1' }, { owner: 'Bo', id: '2' }, { owner: '', id: '3' }
    ]);
    expect(buildBatchSequence(numbered(1), [{ owner: 'Ann' }, { owner: 'Bo' }])).toEqual([{ owner: 'Ann', id: '1' }, { owner: 'Bo' }]);
    expect(() => buildBatchSequence({ varName: 'id', start: 1, end: 20 }, [], 10)).toThrow(/safety limit/i);
  });

  test('parses quoted CSV fields, embedded newlines, escaped quotes, and BOMs', () => {
    const parsed = parseCsvRecords('\uFEFFname,note\r\n"Doe, Jane","Line 1\nLine 2"\r\nBob,"said ""hi"""');
    expect(parsed.headers).toEqual(['name', 'note']);
    expect(parsed.records).toEqual([
      { name: 'Doe, Jane', note: 'Line 1\nLine 2' },
      { name: 'Bob', note: 'said "hi"' }
    ]);
    expect(() => parseCsvRecords('name,name\nA,B')).toThrow(/unique/i);
    expect(() => parseCsvRecords('name\n"unfinished')).toThrow(/unterminated/i);
  });

  test.each([
    ['name,notes;internal;extra\nTea,green', ['name', 'notes;internal;extra']],
    ['Price, EUR;Weight, kg\n1;2', ['Price, EUR', 'Weight, kg']],
    ['Price, EUR;Weight\n1,50;2', ['Price, EUR', 'Weight']],
  ])('the first rows settle which separator %j uses', (text, headers) => {
    expect(parseCsvRecords(text).headers).toEqual(headers);
  });

  test('reads the separator from the header and keeps decimal commas', () => {
    const semicolons = parseCsvRecords('name;price;\r\n"Tea; green";1,50;;\r\nCoffee;2,00\r\n');
    expect(semicolons.headers).toEqual(['name', 'price']);
    expect(semicolons.records).toEqual([{ name: 'Tea; green', price: '1,50' }, { name: 'Coffee', price: '2,00' }]);
    expect(parseCsvRecords('"a,b"\tc\n1\t2').records).toEqual([{ 'a,b': '1', c: '2' }]);
    expect(parseCsvRecords('Item;Price, EUR;Weight, kg\nBolt;12,50;0,3').records)
      .toEqual([{ Item: 'Bolt', 'Price, EUR': '12,50', 'Weight, kg': '0,3' }]);
    expect(parseCsvRecords('name\nDoe, Jane').records).toEqual([{ name: 'Doe, Jane' }]);
    expect(() => parseCsvRecords('name,price\nTea,1,50')).toThrow(/row 2/i);
    expect(() => parseCsvRecords('name,,price\nTea,x,1')).toThrow(/non-empty header/i);
  });

  test('reads UTF-8 first and then the regional encoding', () => {
    const wide = new Uint8Array(new Uint16Array([0xfeff, ...Array.from('Masło', letter => letter.charCodeAt(0))]).buffer);
    expect(decodeCsv(wide, 'pl')).toEqual({ text: 'Masło', encoding: 'utf-16le' });
    const masło = new Uint8Array([0x4d, 0x61, 0x73, 0xb3, 0x6f]);
    expect(decodeCsv(new TextEncoder().encode('Masło'), 'pl')).toEqual({ text: 'Masło', encoding: 'utf-8' });
    expect(decodeCsv(masło, 'pl-PL')).toEqual({ text: 'Masło', encoding: 'windows-1250' });
    expect(decodeCsv(new Uint8Array([0x43, 0x61, 0x66, 0xe9]), 'fr')).toEqual({ text: 'Café', encoding: 'windows-1252' });
  });

  test('pairs columns with variables and keeps the columns that no variable uses', () => {
    const headers = ['Name', 'First name', 'sku'];
    const mapping = matchColumns(['name', 'first_name', 'size'], headers);
    expect(mapping).toEqual({ name: 'Name', first_name: 'First name', size: '' });
    expect(renameColumns([{ Name: 'Tea', 'First name': 'A', sku: '7' }], mapping))
      .toEqual([{ name: 'Tea', first_name: 'A', size: '', sku: '7' }]);
    expect(renameColumns([{ Name: 'Tea' }], {})).toEqual([{ Name: 'Tea' }]);
    expect(renameColumns([{ a: '1', b: '2' }], { a: 'b', b: 'a' })).toEqual([{ a: '2', b: '1' }]);
  });

  test('finds variables in any language and leaves built-in dates out', () => {
    const text = '{{ ilość }} {{first name}} {{ item-id }} {{ $date+7 }} {{ }} {{ ilość }}';
    expect(extractTemplateVariables({ items: [{ text }] })).toEqual(['ilość', 'first name', 'item-id']);
    expect(applyVars('{{ ilość }} for {{ price }}', { ilość: 5, price: 'US$$ $& 3' })).toBe('5 for US$$ $& 3');
  });

  test('finds variables recursively across items, groups, and page templates', () => {
    const variables = extractTemplateVariables({
      items: [{ text: '{{ top }}', children: [{ params: { value: '{{ nested }}' } }] }],
      pageLayouts: [{ htmlContent: '<b>{{ html_value }}</b>', activeTemplate: { params: { code: '{{ code }}' } } }]
    });
    expect(new Set(variables)).toEqual(new Set(['top', 'nested', 'html_value', 'code']));
  });

  test('calculates job and decoded pixel budgets', () => {
    expect(getPrintJobCount({ records: 2, copies: 3, pages: 4 })).toBe(24);
    expect(getRenderPixelCount({ width: 100, height: 50, jobs: 10 })).toBe(50_000);
  });
});
