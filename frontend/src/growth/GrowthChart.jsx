import { useEffect, useMemo, useState } from 'react';
import { Box, Loader, Center, Text } from '@mantine/core';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceArea,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { getCurves } from './growthApi';
import { cmToIn } from './units';

export const DAYS_PER_MONTH = 30.4375;
const WHO_MAX_DAYS = 730;
const HEAD_MAX_DAYS = 1856;
const LB_PER_KG = 2.2046226218;
const CDC_START_MONTHS = 24;
const HEAD_MAX_MONTHS = 60;
const MIN_OLDER_SPAN_MONTHS = 36;
const LOOKAHEAD_MONTHS = 12;
const WFL_MIN_CM = 45;
const WFL_MAX_CM = 110;

// Which chart(s) to draw per tab, WHO first. Over 24 months, Weight and Height
// draw the WHO segment and the CDC segment on one months axis.
export function chartsFor(measure, ageDays) {
  const young = ageDays <= WHO_MAX_DAYS;
  switch (measure) {
    case 'weight':
      return young ? ['who_wfa'] : ['who_wfa', 'cdc_wtage'];
    case 'height':
      return young ? ['who_lhfa'] : ['who_lhfa', 'cdc_statage'];
    case 'head':
      return ['who_hcfa'];
    case 'wfl':
      return ['who_wfl'];
    case 'bmi':
      return ['cdc_bmiage'];
    default:
      return [];
  }
}

const toX = (x, unit) => (unit === 'days' ? x / DAYS_PER_MONTH : x);
const round = (n, d = 2) => Math.round(n * 10 ** d) / 10 ** d;

function yConverter(measure, imperial) {
  if (!imperial) return v => v;
  if (measure === 'weight' || measure === 'wfl') return v => v * LB_PER_KG;
  if (measure === 'height' || measure === 'head') return cmToIn;
  return v => v;
}

function childPoints(measure, history) {
  const pts = [];
  for (const r of history) {
    const months = r.age_days / DAYS_PER_MONTH;
    if (measure === 'weight' && r.weight_kg != null) pts.push({ x: months, y: r.weight_kg });
    else if (measure === 'height' && r.height_cm != null) pts.push({ x: months, y: r.height_cm });
    else if (measure === 'head' && r.head_cm != null && r.age_days <= HEAD_MAX_DAYS)
      pts.push({ x: months, y: r.head_cm });
    else if (measure === 'bmi' && r.bmi != null && r.scores?.bmi)
      pts.push({ x: months, y: r.bmi });
    else if (measure === 'wfl' && r.scores?.wfl && r.height_cm != null && r.weight_kg != null)
      pts.push({ x: r.height_cm, y: r.weight_kg });
  }
  return pts;
}

/**
 * X-axis window in base units (months, or cm for weight-for-length), clamped to
 * the table extent [tableMin, tableMax]. Without it the axis spans the whole
 * table (0-20 years), squashing a toddler's points into the left edge.
 */
export function xDomain({ measure, ageDays, history = [], extent }) {
  const [tMin, tMax] = extent;
  const clamp = ([lo, hi]) => [Math.max(tMin, lo), Math.min(tMax, hi)];
  if (measure === 'wfl') {
    const lens = history
      .map(r => r.height_cm)
      .filter(v => v != null && Number.isFinite(v));
    if (!lens.length) return clamp([WFL_MIN_CM, WFL_MAX_CM]);
    return clamp([
      Math.min(WFL_MIN_CM, Math.min(...lens) - 5),
      Math.max(WFL_MAX_CM, Math.max(...lens) + 5),
    ]);
  }
  const ageMonths = (ageDays ?? 0) / DAYS_PER_MONTH;
  let hi =
    ageDays != null && ageDays <= WHO_MAX_DAYS
      ? CDC_START_MONTHS
      : Math.max(MIN_OLDER_SPAN_MONTHS, ageMonths + LOOKAHEAD_MONTHS);
  if (measure === 'head') hi = Math.min(hi, HEAD_MAX_MONTHS);
  return clamp([0, hi]);
}

export function buildChartData({ measure, curves, history, imperial, ageDays }) {
  const conv = yConverter(measure, imperial);
  const xConv = measure === 'wfl' && imperial ? cmToIn : v => v;
  const rows = new Map();
  const keys = new Set();
  let tMin = Infinity;
  let tMax = -Infinity;
  for (const c of curves) {
    for (const p of c.points) {
      const x = toX(p.x, c.x_unit);
      tMin = Math.min(tMin, x);
      tMax = Math.max(tMax, x);
    }
  }
  const base =
    ageDays === undefined || !Number.isFinite(tMin)
      ? null
      : xDomain({ measure, ageDays, history, extent: [tMin, tMax] });
  const inBase = x => !base || (x >= base[0] - 1e-9 && x <= base[1] + 1e-9);

  for (const c of curves) {
    const isCdc = c.chart.startsWith('cdc_');
    const combined = curves.length > 1;
    for (const p of c.points) {
      const x = toX(p.x, c.x_unit);
      // Combined WHO + CDC charts switch source at 24 months.
      if (combined && !isCdc && x > CDC_START_MONTHS) continue;
      if (combined && isCdc && x < CDC_START_MONTHS) continue;
      if (!inBase(x)) continue;
      const rx = round(xConv(x), 3);
      const row = rows.get(rx) || { x: rx };
      c.percentiles.forEach((pct, i) => {
        if (p.values[i] == null) return;
        row[`p${pct}`] = round(conv(p.values[i]));
        keys.add(pct);
      });
      rows.set(rx, row);
    }
  }
  for (const pt of childPoints(measure, history)) {
    const rx = round(xConv(pt.x), 3);
    const row = rows.get(rx) || { x: rx };
    row.child = round(conv(pt.y));
    rows.set(rx, row);
  }
  const data = [...rows.values()].sort((a, b) => a.x - b.x);
  let domain = base ? base.map(v => round(xConv(v), 3)) : null;
  if (domain && data.length) {
    // Never hide a measured point: widen to include any outside the window.
    domain = [Math.min(domain[0], data[0].x), Math.max(domain[1], data[data.length - 1].x)];
  }
  return { data, percentiles: [...keys].sort((a, b) => a - b), domain };
}

export default function GrowthChart({ measure, sex, ageDays, history, units }) {
  const imperial = units === 'imperial';
  const chartIds = useMemo(() => chartsFor(measure, ageDays), [measure, ageDays]);
  const [curves, setCurves] = useState(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    setCurves(null);
    setFailed(false);
    Promise.all(chartIds.map(id => getCurves(id, sex)))
      .then(res => live && setCurves(res))
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, [chartIds, sex]);

  const { data, percentiles, domain } = useMemo(
    () =>
      curves
        ? buildChartData({ measure, curves, history, imperial, ageDays })
        : { data: [], percentiles: [], domain: null },
    [curves, measure, history, imperial, ageDays]
  );

  if (failed) return <Text c="dimmed">Chart curves could not be loaded.</Text>;
  if (!curves)
    return (
      <Center h={200}>
        <Loader size="sm" />
      </Center>
    );

  const showCdcArea = chartIds.length > 1;
  const xLabel =
    measure === 'wfl' ? (imperial ? 'Length (in)' : 'Length (cm)') : 'Age (months)';
  const yLabel = {
    weight: imperial ? 'lb' : 'kg',
    wfl: imperial ? 'lb' : 'kg',
    height: imperial ? 'in' : 'cm',
    head: imperial ? 'in' : 'cm',
    bmi: 'kg/m²',
  }[measure];
  const xMax = domain ? domain[1] : data.length ? data[data.length - 1].x : CDC_START_MONTHS;

  return (
    <Box>
      <Box h={320} w="100%">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 8, right: 12, bottom: 16, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--mantine-color-gray-3)" />
            <XAxis
              dataKey="x"
              type="number"
              domain={domain ?? ['dataMin', 'dataMax']}
              allowDataOverflow={false}
              tickFormatter={v => round(v, 1)}
              label={{ value: xLabel, position: 'insideBottom', offset: -8 }}
            />
            <YAxis
              domain={['auto', 'auto']}
              width={44}
              tickFormatter={v => round(v, 1)}
              label={{ value: yLabel, angle: -90, position: 'insideLeft' }}
            />
            <Tooltip />
            <Legend verticalAlign="top" height={28} />
            {showCdcArea && (
              <ReferenceArea
                x1={CDC_START_MONTHS}
                x2={xMax}
                fill="var(--mantine-color-gray-5)"
                fillOpacity={0.15}
                label={{ value: 'CDC (from 24 mo)', position: 'insideTopRight' }}
              />
            )}
            {percentiles.map(pct => (
              <Line
                key={pct}
                type="monotone"
                dataKey={`p${pct}`}
                name={`P${pct}`}
                stroke="var(--mantine-color-gray-6)"
                strokeWidth={pct === 50 ? 2 : 1}
                strokeDasharray={pct === 50 ? undefined : '4 3'}
                dot={false}
                connectNulls
                isAnimationActive={false}
              />
            ))}
            <Line
              type="linear"
              dataKey="child"
              name="Measured"
              stroke="var(--mantine-color-blue-6)"
              strokeWidth={2}
              dot={{ r: 4 }}
              connectNulls
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </Box>
      {chartIds.some(id => id === 'who_hcfa') && (
        <Text size="xs" c="dimmed">
          Head circumference is charted to age 5.
        </Text>
      )}
    </Box>
  );
}
