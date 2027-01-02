import { expect, test } from 'vitest';
import { fontFaces, fontFamily, fontName } from './fonts';

test('a font goes by the same name where it is declared and where it is used', () => {
  for (const [file, name] of [['Roboto.ttf', 'Roboto'], ['MyFont (1).TTF', 'MyFont (1)'], ['Łódź+Sans.otf', 'Łódź+Sans'], ['Open.Sans.ttf', 'Open.Sans'], ['a"b\'c,d.ttf', 'abcd']]) {
    expect(fontName(file)).toBe(name);
    expect(fontFaces([{ name: file, file_path: `data/fonts/${file}` }])).toContain(`font-family: "${name}"`);
  }
  expect(fontFamily(undefined, 'Roboto.ttf')).toBe('"Roboto"');
  expect(fontFamily()).toBe('"Arial"');
});

test('a file name cannot break out of its declaration', () => {
  const css = fontFaces([{ name: 'x.ttf', file_path: 'data\\fonts\\a b") ; } (1).ttf' }, { name: 'up.ttf', file_path: '../secret.ttf' }, { name: 3 }, null]);
  expect(css).toBe('@font-face { font-family: "x"; src: url("/data/fonts/a%20b%22)%20%3B%20%7D%20(1).ttf"); }');
});
