import { describe, test, expect } from 'vitest';
import { rest } from 'msw';
import { server } from '../../test-utils/mocks/server';
import {
  getSummary,
  setSex,
  addMeasurement,
  updateHead,
  deleteHead,
  updateHeight,
  deleteHeight,
  errorMessage,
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

  test('updateHeight PATCHes /heights/4', async () => {
    let body;
    server.use(
      rest.patch('*/growth/patient/7/heights/4', async (req, res, ctx) => {
        body = await req.json();
        return res(ctx.json({ id: 4 }));
      })
    );
    expect(await updateHeight(7, 4, { height_cm: 80 })).toEqual({ id: 4 });
    expect(body).toEqual({ height_cm: 80 });
  });

  test('deleteHeight DELETEs /heights/4', async () => {
    let hit = false;
    server.use(
      rest.delete('*/growth/patient/7/heights/4', (req, res, ctx) => {
        hit = true;
        return res(ctx.status(204));
      })
    );
    await deleteHeight(7, 4);
    expect(hit).toBe(true);
  });

  test('errorMessage reads apiClient error shape', () => {
    expect(errorMessage({ data: { detail: 'Nope' }, message: 'x' }, 'fb')).toBe('Nope');
    expect(errorMessage({ data: { detail: null }, message: 'Conflict msg' }, 'fb')).toBe(
      'Conflict msg'
    );
    expect(errorMessage({ data: { detail: [{ msg: 'bad' }] } }, 'fb')).toBe('fb');
    expect(errorMessage(undefined, 'fb')).toBe('fb');
  });

  test('409 from the API surfaces the server message', async () => {
    server.use(
      rest.post('*/growth/patient/7/measurements', (req, res, ctx) =>
        res(
          ctx.status(409),
          ctx.json({ status: 'fail', message: 'Already recorded. Edit the existing one.' })
        )
      )
    );
    let caught;
    try {
      await addMeasurement(7, { measured_on: '2026-01-02', head_cm: 40 });
    } catch (e) {
      caught = e;
    }
    expect(errorMessage(caught, 'fb')).toBe('Already recorded. Edit the existing one.');
  });
});
