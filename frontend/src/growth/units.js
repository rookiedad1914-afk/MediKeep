const KG_PER_LB = 0.45359237;
const CM_PER_IN = 2.54;

export const lbOzToKg = (lb, oz = 0) =>
  ((Number(lb) || 0) + (Number(oz) || 0) / 16) * KG_PER_LB;

export function kgToLbOz(kg) {
  const totalOz = Math.round((kg / KG_PER_LB) * 16 * 10) / 10;
  let lb = Math.floor(totalOz / 16);
  let oz = Math.round((totalOz - lb * 16) * 10) / 10;
  if (oz >= 16) {
    lb += 1;
    oz = 0;
  }
  return { lb, oz };
}

export const inToCm = inches => inches * CM_PER_IN;
export const cmToIn = cm => cm / CM_PER_IN;

// Flags are strict (< 3 low, > 97 high), so round toward the flag side there:
// 2.6 must read 2nd (not 3rd) beside "below 3rd percentile", 97.4 must read 98th.
export function percentileOrdinal(p) {
  if (p < 3) return Math.floor(p);
  if (p > 97) return Math.ceil(p);
  return Math.round(p);
}

export function formatPercentile(p) {
  if (p === null || p === undefined || !Number.isFinite(p)) return '—';
  if (p < 1) return '<1st';
  if (p > 99) return '>99th';
  const n = percentileOrdinal(p);
  const mod100 = n % 100;
  let suffix = 'th';
  if (mod100 < 11 || mod100 > 13) {
    const mod10 = n % 10;
    if (mod10 === 1) suffix = 'st';
    else if (mod10 === 2) suffix = 'nd';
    else if (mod10 === 3) suffix = 'rd';
  }
  return `${n}${suffix}`;
}
