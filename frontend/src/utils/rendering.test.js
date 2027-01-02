import { expect, test, vi } from 'vitest';
import { renderCode } from '../rendering/codes';
import { processHtmlDynamicElements } from './rendering';

vi.mock('../rendering/codes', () => ({ renderCode: vi.fn(async () => 'data:image/png;base64,') }));

test('a picture that came with the HTML never stands in for the code of a row', async () => {
  const container = document.createElement('div');
  container.innerHTML = '<div class="catlabel-code" data-type="qrcode" data-value="NEW"><img width="1" height="1" src="data:image/png;base64,OLD"></div>';
  vi.spyOn(HTMLImageElement.prototype, 'complete', 'get').mockReturnValue(true);
  vi.spyOn(HTMLImageElement.prototype, 'naturalWidth', 'get').mockReturnValue(1);
  await processHtmlDynamicElements(container);
  expect(renderCode).toHaveBeenCalledExactlyOnceWith('qrcode', 'NEW', 'code128', 1, 1);
  expect(container.innerHTML).not.toContain('OLD');
});
