import { useState, useEffect } from 'react';

export type Breakpoint = 'mobile' | 'tablet' | 'desktop';

export function getBreakpoint(): Breakpoint {
  if (typeof window === 'undefined') return 'desktop';
  if (window.innerWidth < 768) return 'mobile';
  if (window.innerWidth < 1100) return 'tablet';
  return 'desktop';
}

export function useBreakpoint(): Breakpoint {
  const [bp, setBp] = useState<Breakpoint>(getBreakpoint);
  useEffect(() => {
    const mql768  = window.matchMedia('(min-width: 768px)');
    const mql1100 = window.matchMedia('(min-width: 1100px)');
    const handler = () => setBp(getBreakpoint());
    mql768.addEventListener('change', handler);
    mql1100.addEventListener('change', handler);
    return () => {
      mql768.removeEventListener('change', handler);
      mql1100.removeEventListener('change', handler);
    };
  }, []);
  return bp;
}
