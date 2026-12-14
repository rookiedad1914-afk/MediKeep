import { describe, test, expect } from 'vitest';
import {
  lbOzToKg,
  kgToLbOz,
  inToCm,
  cmToIn,
  formatPercentile,
} from '../units';

describe('growth units', () => {
  test('lbOzToKg(26, 7.3) is about 12.0 kg', () => {
    expect(lbOzToKg(26, 7.3)).toBeCloseTo(12.0, 2);
  });

  test('kgToLbOz round trips', () => {
    const { lb, oz } = kgToLbOz(12.0);
    expect(lb).toBe(26);
    expect(lbOzToKg(lb, oz)).toBeCloseTo(12.0, 2);
  });

  test('kgToLbOz never yields 16 oz', () => {
    const { lb, oz } = kgToLbOz(lbOzToKg(7, 15.99));
    expect(oz).toBeLessThan(16);
    expect(lb * 16 + oz).toBeCloseTo(7 * 16 + 15.99, 1);
  });

  test('inToCm and cmToIn', () => {
    expect(inToCm(1)).toBeCloseTo(2.54, 5);
    expect(cmToIn(48)).toBeCloseTo(18.898, 2);
    expect(cmToIn(inToCm(30))).toBeCloseTo(30, 5);
  });

  test.each([
    [0.4, '<1st'],
    [1, '1st'],
    [2, '2nd'],
    [2.6, '2nd'],
    [2.999, '2nd'],
    [1.4, '1st'],
    [2.6, '2nd'],
    [2.999, '2nd'],
    [3, '3rd'],
    [3.4, '3rd'],
    [96.6, '97th'],
    [97, '97th'],
    [97.001, '98th'],
    [97.4, '98th'],
    [98.6, '99th'],
    [3.4, '3rd'],
    [96.6, '97th'],
    [97, '97th'],
    [97.001, '98th'],
    [97.4, '98th'],
    [98.6, '99th'],
    [1.4, '1st'],
    [4, '4th'],
    [11, '11th'],
    [12, '12th'],
    [13, '13th'],
    [21, '21st'],
    [22, '22nd'],
    [62.4, '62nd'],
    [99, '99th'],
    [99.6, '>99th'],
  ])('formatPercentile(%s) = %s', (p, expected) => {
    expect(formatPercentile(p)).toBe(expected);
  });

  test.each([[null], [undefined], [NaN], [Infinity]])(
    'formatPercentile(%s) = em dash',
    p => {
      expect(formatPercentile(p)).toBe('—');
    }
  );
});
