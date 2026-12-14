import { describe, test, expect } from 'vitest';
import { buildChartData, xDomain, DAYS_PER_MONTH } from '../GrowthChart';

const who = (points, chart = 'who_wfa') => ({
  chart,
  x_unit: 'days',
  percentiles: [3, 50, 97],
  points: points.map(x => ({ x, values: [1, 2, 3] })),
});
const cdc = (points, chart = 'cdc_wtage') => ({
  chart,
  x_unit: 'months',
  percentiles: [3, 50, 97],
  points: points.map(x => ({ x, values: [4, 5, 6] })),
});

describe('buildChartData', () => {
  test('converts WHO days to months', () => {
    const { data } = buildChartData({
      measure: 'weight',
      curves: [who([0, 365.25])],
      history: [],
      imperial: false,
    });
    expect(data.map(r => r.x)).toEqual([0, 12]);
    expect(data[1]).toMatchObject({ p3: 1, p50: 2, p97: 3 });
  });

  test('combined chart: WHO not drawn past 24 mo, CDC not before 24 mo', () => {
    const whoDays = [0, 700, 730, 731, 760, 1000].map(Number);
    const { data } = buildChartData({
      measure: 'weight',
      curves: [who(whoDays), cdc([23.5, 24, 24.5, 30])],
      history: [],
      imperial: false,
    });
    for (const r of data) {
      if (r.x > 24) expect(r.p50).toBe(5); // CDC
      if (r.x < 24) expect(r.p50).toBe(2); // WHO
    }
    expect(data.some(r => r.x === 23.5)).toBe(false);
    expect(data.some(r => r.x > 24 && r.p50 === 2)).toBe(false);
  });

  test('imperial converts weight values and wfl lengths', () => {
    const w = buildChartData({
      measure: 'weight',
      curves: [who([0])],
      history: [{ age_days: 0, weight_kg: 10 }],
      imperial: true,
    });
    expect(w.data[0].p97).toBeCloseTo(3 * 2.2046, 2);
    expect(w.data[0].child).toBeCloseTo(22.05, 2);
    const wfl = buildChartData({
      measure: 'wfl',
      curves: [{ chart: 'who_wfl', x_unit: 'cm', percentiles: [50], points: [{ x: 50.8, values: [3] }] }],
      history: [{ age_days: 30, weight_kg: 3, height_cm: 50.8, scores: { wfl: { z: 0 } } }],
      imperial: true,
    });
    expect(wfl.data).toHaveLength(1);
    expect(wfl.data[0].x).toBeCloseTo(20, 3);
    expect(wfl.data[0].child).toBeCloseTo(6.61, 2);
  });

  test('height in imperial converts cm to inches', () => {
    const { data } = buildChartData({
      measure: 'height',
      curves: [who([0], 'who_lhfa')],
      history: [{ age_days: 0, height_cm: 50.8 }],
      imperial: true,
    });
    expect(data[0].child).toBeCloseTo(20, 2);
  });

  test('clips curves to the age window when ageDays is given', () => {
    const days = [];
    for (let d = 0; d <= 1856; d += 7) days.push(d);
    const { data, domain } = buildChartData({
      measure: 'weight',
      curves: [who(days)],
      history: [{ age_days: 300, weight_kg: 9 }],
      imperial: false,
      ageDays: 400,
    });
    expect(domain).toEqual([0, 24]);
    expect(Math.max(...data.map(r => r.x))).toBeLessThanOrEqual(24);
    expect(data.find(r => r.child != null).x).toBeCloseTo(300 / DAYS_PER_MONTH, 3);
  });
});

describe('xDomain', () => {
  const ageExt = [0, 240.5];
  test('under 24 months is 0-24 months', () => {
    expect(xDomain({ measure: 'weight', ageDays: 100, extent: ageExt })).toEqual([0, 24]);
    expect(xDomain({ measure: 'height', ageDays: 730, extent: ageExt })).toEqual([0, 24]);
  });

  test('older: 0 to max(36, age + 12) months, capped at table max', () => {
    const just = xDomain({ measure: 'weight', ageDays: 731, extent: ageExt });
    expect(just[0]).toBe(0);
    expect(just[1]).toBeGreaterThanOrEqual(36);
    expect(just[1]).toBeCloseTo(731 / DAYS_PER_MONTH + 12, 6);
    const at5y = xDomain({ measure: 'weight', ageDays: 1826, extent: ageExt });
    expect(at5y[1]).toBeCloseTo(1826 / DAYS_PER_MONTH + 12, 6);
    expect(xDomain({ measure: 'weight', ageDays: 7000, extent: ageExt })).toEqual([0, 240.5]);
  });

  test('bmi starts where its table starts', () => {
    const b = xDomain({ measure: 'bmi', ageDays: 800, extent: [24, 240.5] });
    expect(b[0]).toBe(24);
    expect(b[1]).toBeCloseTo(800 / DAYS_PER_MONTH + 12, 6);
  });

  test('head is capped at 60 months', () => {
    expect(xDomain({ measure: 'head', ageDays: 300, extent: [0, 61] })).toEqual([0, 24]);
    expect(xDomain({ measure: 'head', ageDays: 3000, extent: [0, 61] })).toEqual([0, 60]);
    const d = xDomain({ measure: 'head', ageDays: 1000, extent: [0, 61] });
    expect(d[0]).toBe(0);
    expect(d[1]).toBeCloseTo(1000 / DAYS_PER_MONTH + 12, 6);
  });

  test('weight-for-length stays in cm around the child within the table', () => {
    const ext = [45, 110];
    expect(xDomain({ measure: 'wfl', history: [], extent: ext })).toEqual([45, 110]);
    expect(
      xDomain({ measure: 'wfl', history: [{ height_cm: 60 }, { height_cm: 75 }], extent: ext })
    ).toEqual([45, 110]);
    expect(
      xDomain({ measure: 'wfl', history: [{ height_cm: 47 }], extent: [40, 120] })
    ).toEqual([42, 110]);
  });
});
