import { describe, test, expect, vi, beforeEach } from 'vitest';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { rest } from 'msw';
import { Notifications } from '@mantine/notifications';
import { server } from '../../test-utils/mocks/server';
import render from '../../test-utils/render';

let mockPatient;
vi.mock('../../hooks/useGlobalData', () => ({
  useCurrentPatient: () => ({ patient: mockPatient, loading: false }),
}));

import GrowthPage from '../GrowthPage';

const emptyLatest = { weight: null, height: null, head: null, wfl: null, bmi: null };

const summary = (over = {}) => ({
  eligible: true,
  sex: 'F',
  age_days: 400,
  latest: emptyLatest,
  history: [],
  ...over,
});

const useSummary = body =>
  server.use(
    rest.get('*/growth/patient/7', (req, res, ctx) => res(ctx.json(body))),
    rest.get('*/growth/curves/:chart', (req, res, ctx) =>
      res(
        ctx.json({
          chart: req.params.chart,
          x_unit: 'days',
          percentiles: [3, 50, 97],
          points: [],
        })
      )
    )
  );

const renderPage = () =>
  render(
    <>
      <Notifications />
      <GrowthPage />
    </>
  );

beforeEach(() => {
  localStorage.clear();
  mockPatient = { id: 7, first_name: 'Ada', birth_date: '2025-01-01' };
});

describe('GrowthPage', () => {
  test('shows sex prompt when sex is null', async () => {
    useSummary(summary({ sex: null }));
    let body;
    server.use(
      rest.put('*/growth/patient/7/sex', async (req, res, ctx) => {
        body = await req.json();
        return res(ctx.json({ sex: 'M' }));
      })
    );
    renderPage();
    const boys = await screen.findByRole('button', { name: /boys/i });
    expect(screen.getByRole('button', { name: /girls/i })).toBeInTheDocument();
    await userEvent.click(boys);
    await waitFor(() => expect(body).toEqual({ sex: 'M' }));
  });

  test('under 24 months: WFL tab shown, BMI tab hidden', async () => {
    useSummary(summary({ age_days: 400 }));
    renderPage();
    expect(
      await screen.findByRole('tab', { name: /weight-for-length/i })
    ).toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: /^bmi$/i })).not.toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /^length$/i })).toBeInTheDocument();
  });

  test('24 months and over: BMI tab shown, WFL tab hidden', async () => {
    useSummary(summary({ age_days: 3000 }));
    renderPage();
    expect(await screen.findByRole('tab', { name: /^bmi$/i })).toBeInTheDocument();
    expect(
      screen.queryByRole('tab', { name: /weight-for-length/i })
    ).not.toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /^height$/i })).toBeInTheDocument();
  });

  test('flag badge copy', async () => {
    useSummary(
      summary({
        latest: {
          ...emptyLatest,
          weight: {
            value: 6.1,
            unit: 'kg',
            measured_on: '2026-12-01',
            score: { chart: 'who_wfa', z: -2.2, percentile: 1.4, flag: 'low' },
          },
          height: {
            value: 80,
            unit: 'cm',
            measured_on: '2026-12-01',
            score: { chart: 'who_lhfa', z: 2.2, percentile: 98.6, flag: 'high' },
          },
        },
      })
    );
    renderPage();
    expect(await screen.findByText('below 3rd percentile')).toBeInTheDocument();
    expect(screen.getByText('above 97th percentile')).toBeInTheDocument();
  });

  test('null score renders an em dash, not NaN', async () => {
    useSummary(
      summary({
        latest: {
          ...emptyLatest,
          head: {
            value: 47,
            unit: 'cm',
            measured_on: '2026-12-01',
            score: null,
          },
        },
      })
    );
    renderPage();
    await screen.findByText(/head/i, { selector: 'td' });
    expect(screen.queryByText(/NaN/)).not.toBeInTheDocument();
    expect(screen.getAllByText('—').length).toBeGreaterThan(0);
  });

  test('ineligible patient gets a plain message', async () => {
    useSummary(summary({ eligible: false, age_days: 8000 }));
    renderPage();
    expect(
      await screen.findByText(/only available for patients under 20/i)
    ).toBeInTheDocument();
  });
});
