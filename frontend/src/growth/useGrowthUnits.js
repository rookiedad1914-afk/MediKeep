import { useCallback, useEffect, useState } from 'react';

const KEY = 'growth.units';
const EVENT = 'growth-units-change';

const read = () => {
  try {
    return localStorage.getItem(KEY) === 'metric' ? 'metric' : 'imperial';
  } catch {
    return 'imperial';
  }
};

/** Unit toggle ('imperial' | 'metric') persisted under localStorage `growth.units`. */
export default function useGrowthUnits() {
  const [units, setUnitsState] = useState(read);

  useEffect(() => {
    // The event carries the choice, so it holds even when storage is unavailable.
    const sync = e =>
      setUnitsState(e?.detail === 'metric' || e?.detail === 'imperial' ? e.detail : read());
    window.addEventListener(EVENT, sync);
    return () => window.removeEventListener(EVENT, sync);
  }, []);

  const setUnits = useCallback(next => {
    try {
      localStorage.setItem(KEY, next);
    } catch {
      // storage unavailable: keep the choice for this session only
    }
    setUnitsState(next);
    window.dispatchEvent(new CustomEvent(EVENT, { detail: next }));
  }, []);

  return [units, setUnits];
}
