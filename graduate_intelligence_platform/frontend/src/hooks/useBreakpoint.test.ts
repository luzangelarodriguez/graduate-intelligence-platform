import { describe, it, expect, vi, beforeEach } from 'vitest';
import { getBreakpoint } from './useBreakpoint';

function setWidth(width: number) {
  Object.defineProperty(window, 'innerWidth', { writable: true, configurable: true, value: width });
}

describe('getBreakpoint', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('returns mobile for width < 768', () => {
    setWidth(360);
    expect(getBreakpoint()).toBe('mobile');
  });

  it('returns mobile at 767', () => {
    setWidth(767);
    expect(getBreakpoint()).toBe('mobile');
  });

  it('returns tablet at 768', () => {
    setWidth(768);
    expect(getBreakpoint()).toBe('tablet');
  });

  it('returns tablet at 1099', () => {
    setWidth(1099);
    expect(getBreakpoint()).toBe('tablet');
  });

  it('returns desktop at 1100', () => {
    setWidth(1100);
    expect(getBreakpoint()).toBe('desktop');
  });

  it('returns desktop at 1440', () => {
    setWidth(1440);
    expect(getBreakpoint()).toBe('desktop');
  });
});
