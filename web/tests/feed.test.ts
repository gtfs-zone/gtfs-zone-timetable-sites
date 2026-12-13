import { describe, expect, it } from 'vitest';

import { textColor } from '../src/views/route';

describe('textColor', () => {
  it('keeps the feed text color only when it contrasts enough', () => {
    expect(textColor('DA291C', 'FFFFFF')).toBe('FFFFFF');
    expect(textColor('FFFF00', 'FFFFFF')).toBe('000000');
    expect(textColor('000000', null)).toBe('FFFFFF');
  });
});
