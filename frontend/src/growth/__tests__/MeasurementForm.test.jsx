import { describe, test, expect, vi, beforeEach } from 'vitest';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { rest } from 'msw';
import { Notifications } from '@mantine/notifications';
import { server } from '../../test-utils/mocks/server';
import render from '../../test-utils/render';
import MeasurementForm from '../MeasurementForm';

const isoDaysAgo = n => {
  const d = new Date();
  d.setDate(d.getDate() - n);
  return d.toLocaleDateString('en-CA');
};

const renderForm = (props = {}) =>
  render(
    <>
      <Notifications />
      <MeasurementForm
        opened
        onClose={vi.fn()}
        onSaved={vi.fn()}
        patientId={7}
        birthDate={isoDaysAgo(400)}
        {...props}
      />
    </>
  );

beforeEach(() => localStorage.clear());

describe('MeasurementForm', () => {
  test('length label under 24 months', async () => {
    renderForm();
    expect(await screen.findByText('Length (lying down)')).toBeInTheDocument();
  });

  test('height label from 24 months', async () => {
    renderForm({ birthDate: isoDaysAgo(1500) });
    expect(await screen.findByText(/^Height/)).toBeInTheDocument();
    expect(screen.queryByText('Length (lying down)')).not.toBeInTheDocument();
  });

  test('submit disabled with no values', async () => {
    renderForm();
    const save = await screen.findByRole('button', { name: /save/i });
    expect(save).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/^lb$/i), '20');
    expect(save).toBeEnabled();
  });

  test('inputs are decimal-mode for mobile', async () => {
    renderForm();
    expect(await screen.findByLabelText(/^lb$/i)).toHaveAttribute(
      'inputmode',
      'decimal'
    );
  });

  test('posts metric values converted from lb/oz', async () => {
    let body;
    server.use(
      rest.post('*/growth/patient/7/measurements', async (req, res, ctx) => {
        body = await req.json();
        return res(
          ctx.json({ vitals_id: 1, vitals_duplicate: false, head_measurement_id: null })
        );
      })
    );
    const onSaved = vi.fn();
    renderForm({ onSaved });
    await userEvent.type(await screen.findByLabelText(/^lb$/i), '20');
    await userEvent.type(screen.getByLabelText(/^oz$/i), '8');
    await userEvent.click(screen.getByRole('button', { name: /save/i }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(body.weight_kg).toBeCloseTo(9.2986, 2);
    expect(body.height_cm).toBeUndefined();
  });

  test('duplicate notification', async () => {
    server.use(
      rest.post('*/growth/patient/7/measurements', (req, res, ctx) =>
        res(
          ctx.json({ vitals_id: null, vitals_duplicate: true, head_measurement_id: null })
        )
      )
    );
    renderForm();
    await userEvent.type(await screen.findByLabelText(/^lb$/i), '20');
    await userEvent.click(screen.getByRole('button', { name: /save/i }));
    expect(
      await screen.findByText('Weight/height already recorded for that day')
    ).toBeInTheDocument();
  });

  const captureBody = () => {
    const box = {};
    server.use(
      rest.post('*/growth/patient/7/measurements', async (req, res, ctx) => {
        box.body = await req.json();
        return res(
          ctx.json({ vitals_id: 1, vitals_duplicate: false, head_measurement_id: null })
        );
      })
    );
    return box;
  };

  test('unit toggle converts height and head instead of relabelling them', async () => {
    const box = captureBody();
    const onSaved = vi.fn();
    renderForm({ onSaved });
    const [hIn, hdIn] = await screen.findAllByLabelText(/^inches$/i);
    await userEvent.type(hIn, '30');
    await userEvent.type(hdIn, '18');
    await userEvent.click(screen.getByText('kg / cm'));
    const [hCm, hdCm] = screen.getAllByLabelText(/^cm$/i);
    expect(hCm.value).toBe('76.2');
    expect(hdCm.value).toBe('45.72');
    await userEvent.click(screen.getByText('lb / in'));
    const [hIn2, hdIn2] = screen.getAllByLabelText(/^inches$/i);
    expect(hIn2.value).toBe('30');
    expect(hdIn2.value).toBe('18');
    await userEvent.click(screen.getByText('kg / cm'));
    await userEvent.click(screen.getByRole('button', { name: /save/i }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(box.body.height_cm).toBeCloseTo(76.2, 6);
    expect(box.body.head_cm).toBeCloseTo(45.72, 6);
  });

  test('unit toggle converts weight between lb/oz and kg', async () => {
    renderForm();
    await userEvent.type(await screen.findByLabelText(/^lb$/i), '26');
    await userEvent.type(screen.getByLabelText(/^oz$/i), '7.3');
    await userEvent.click(screen.getByText('kg / cm'));
    expect(parseFloat(screen.getByLabelText(/^kg$/i).value)).toBeCloseTo(12, 2);
    await userEvent.click(screen.getByText('lb / in'));
    expect(screen.getByLabelText(/^lb$/i).value).toBe('26');
    expect(parseFloat(screen.getByLabelText(/^oz$/i).value)).toBeCloseTo(7.3, 1);
  });

  test('height is sent unrounded', async () => {
    const box = captureBody();
    const onSaved = vi.fn();
    renderForm({ onSaved });
    await userEvent.type(await screen.findAllByLabelText(/^inches$/i).then(x => x[0]), '30.13');
    await userEvent.click(screen.getByRole('button', { name: /save/i }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(box.body.height_cm).toBeCloseTo(30.13 * 2.54, 6);
  });

  test('409 shows the server message', async () => {
    server.use(
      rest.post('*/growth/patient/7/measurements', (req, res, ctx) =>
        res(
          ctx.status(409),
          ctx.json({ status: 'fail', message: 'A head circumference measurement is already recorded. Edit the existing one.' })
        )
      )
    );
    renderForm();
    await userEvent.type(await screen.findAllByLabelText(/^inches$/i).then(x => x[1]), '17');
    await userEvent.click(screen.getByRole('button', { name: /save/i }));
    expect(await screen.findByText(/already recorded. Edit the existing one/)).toBeInTheDocument();
  });

  test('help text says heights are corrected in the Growth tab', async () => {
    renderForm();
    expect(await screen.findByText(/correct a height in the Growth tab/i)).toBeInTheDocument();
  });
});
