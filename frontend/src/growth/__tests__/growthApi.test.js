import { describe, test, expect } from 'vitest';
import { rest } from 'msw';
import { server } from '../../test-utils/mocks/server';
import {
  getSummary,
  setSex,
  addMeasurement,
  updateHead,
  deleteHead,
  getCurves,
} from '../growthApi';

describe('growthApi', () => {
  test('getSummary GETs /growth/patient/7', async () => {
    server.use(
      rest.get('*/growth/patient/7', (req, res, ctx) =>
        res(ctx.json({ sex: 'F' }))
      )
    );
    expect(await getSummary(7)).toEqual({ sex: 'F' });
  });

  test('setSex PUTs sex body', async () => {
    let body;
    server.use(
      rest.put('*/growth/patient/7/sex', async (req, res, ctx) => {
        body = await req.json();
        return res(ctx.json({ sex: 'M' }));
      })
    );
    await setSex(7, 'M');
    expect(body).toEqual({ sex: 'M' });
  });

  test('addMeasurement POSTs to /measurements', async () => {
    let body;
    server.use(
      rest.post('*/growth/patient/7/measurements', async (req, res, ctx) => {
        body = await req.json();
        return res(ctx.json({ vitals_id: 1 }));
      })
    );
    const m = { measured_on: '2026-01-02', weight_kg: 5, head_cm: 40 };
    expect(await addMeasurement(7, m)).toEqual({ vitals_id: 1 });
    expect(body).toEqual(m);
  });

  test('updateHead PATCHes /measurements/9', async () => {
    let body;
    server.use(
      rest.patch('*/growth/patient/7/measurements/9', async (req, res, ctx) => {
        body = await req.json();
        return res(ctx.json({ id: 9 }));
      })
    );
    expect(await updateHead(7, 9, { head_cm: 41 })).toEqual({ id: 9 });
    expect(body).toEqual({ head_cm: 41 });
  });

  test('deleteHead DELETEs /measurements/9', async () => {
    let hit = false;
    server.use(
      rest.delete('*/growth/patient/7/measurements/9', (req, res, ctx) => {
        hit = true;
        return res(ctx.status(204));
      })
    );
    await deleteHead(7, 9);
    expect(hit).toBe(true);
  });

  test('getCurves passes sex as query param', async () => {
    let sex;
    server.use(
      rest.get('*/growth/curves/wfa', (req, res, ctx) => {
        sex = req.url.searchParams.get('sex');
        return res(ctx.json({ chart: 'wfa' }));
      })
    );
    expect(await getCurves('wfa', 'F')).toEqual({ chart: 'wfa' });
    expect(sex).toBe('F');
  });
});
