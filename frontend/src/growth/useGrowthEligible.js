import { useEffect, useState } from 'react';
import { getSummary } from './growthApi';

/** True when the patient's growth summary says they are eligible (under 20 y). */
export default function useGrowthEligible(patientId) {
  const [eligible, setEligible] = useState(false);

  useEffect(() => {
    let live = true;
    setEligible(false);
    if (patientId) {
      getSummary(patientId)
        .then(s => live && setEligible(Boolean(s?.eligible)))
        .catch(() => live && setEligible(false));
    }
    return () => {
      live = false;
    };
  }, [patientId]);

  return eligible;
}
