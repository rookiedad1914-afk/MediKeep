import { useMemo, useState } from 'react';
import {
  Button,
  Fieldset,
  Group,
  Modal,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
} from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { addMeasurement } from './growthApi';
import { inToCm, lbOzToKg } from './units';
import useGrowthUnits from './useGrowthUnits';

const WHO_MAX_DAYS = 730; // matches the backend: WHO charts through 730 days

const today = () => new Date().toLocaleDateString('en-CA');

const toNumber = s => {
  const n = parseFloat(String(s).replace(',', '.'));
  return Number.isFinite(n) && n > 0 ? n : null;
};

const ageDaysOn = (birthDate, on) => {
  if (!birthDate || !on) return null;
  const b = Date.parse(`${birthDate}T00:00:00Z`);
  const d = Date.parse(`${on}T00:00:00Z`);
  if (Number.isNaN(b) || Number.isNaN(d)) return null;
  return Math.round((d - b) / 86400000);
};

const decimal = { inputMode: 'decimal', autoComplete: 'off' };

export default function MeasurementForm({
  opened,
  onClose,
  onSaved,
  patientId,
  birthDate,
}) {
  const [units, setUnits] = useGrowthUnits();
  const [date, setDate] = useState(today);
  const [lb, setLb] = useState('');
  const [oz, setOz] = useState('');
  const [kg, setKg] = useState('');
  const [height, setHeight] = useState('');
  const [head, setHead] = useState('');
  const [saving, setSaving] = useState(false);

  const imperial = units === 'imperial';

  const payload = useMemo(() => {
    const out = {};
    const w = imperial
      ? toNumber(lb) !== null || toNumber(oz) !== null
        ? lbOzToKg(toNumber(lb) ?? 0, toNumber(oz) ?? 0)
        : null
      : toNumber(kg);
    const h = toNumber(height);
    const hd = toNumber(head);
    if (w !== null && w > 0) out.weight_kg = Math.round(w * 1000) / 1000;
    if (h !== null) out.height_cm = Math.round((imperial ? inToCm(h) : h) * 10) / 10;
    if (hd !== null) out.head_cm = Math.round((imperial ? inToCm(hd) : hd) * 10) / 10;
    return out;
  }, [imperial, lb, oz, kg, height, head]);

  const hasValue = Object.keys(payload).length > 0;
  const age = ageDaysOn(birthDate, date);
  const lengthLabel =
    age !== null && age <= WHO_MAX_DAYS ? 'Length (lying down)' : 'Height';

  const reset = () => {
    setLb('');
    setOz('');
    setKg('');
    setHeight('');
    setHead('');
  };

  const submit = async e => {
    e.preventDefault();
    if (!hasValue || saving) return;
    setSaving(true);
    try {
      const result = await addMeasurement(patientId, {
        measured_on: date,
        ...payload,
      });
      if (result?.vitals_duplicate) {
        notifications.show({
          color: 'yellow',
          message: 'Weight/height already recorded for that day',
        });
      } else {
        notifications.show({ color: 'green', message: 'Measurement saved' });
      }
      reset();
      onSaved?.(result);
      onClose?.();
    } catch (err) {
      const detail = err?.response?.data?.detail;
      notifications.show({
        color: 'red',
        message:
          typeof detail === 'string' ? detail : 'Could not save the measurement',
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title="Add measurement"
      size="md"
      fullScreen={
        typeof window !== 'undefined' && window.innerWidth < 480
      }
    >
      <form onSubmit={submit}>
        <Stack gap="md">
          <Group justify="space-between" align="flex-end" wrap="wrap">
            <TextInput
              label="Date"
              type="date"
              value={date}
              max={today()}
              onChange={e => setDate(e.currentTarget.value)}
              required
            />
            <SegmentedControl
              aria-label="Units"
              value={units}
              onChange={setUnits}
              data={[
                { value: 'imperial', label: 'lb / in' },
                { value: 'metric', label: 'kg / cm' },
              ]}
            />
          </Group>

          <Fieldset legend="Weight">
            {imperial ? (
              <SimpleGrid cols={2}>
                <TextInput label="lb" value={lb} onChange={e => setLb(e.currentTarget.value)} {...decimal} />
                <TextInput label="oz" value={oz} onChange={e => setOz(e.currentTarget.value)} {...decimal} />
              </SimpleGrid>
            ) : (
              <TextInput label="kg" value={kg} onChange={e => setKg(e.currentTarget.value)} {...decimal} />
            )}
          </Fieldset>

          <Fieldset legend={lengthLabel}>
            <TextInput
              label={imperial ? 'inches' : 'cm'}
              value={height}
              onChange={e => setHeight(e.currentTarget.value)}
              {...decimal}
            />
          </Fieldset>

          <Fieldset legend="Head circumference">
            <TextInput
              label={imperial ? 'inches' : 'cm'}
              value={head}
              onChange={e => setHead(e.currentTarget.value)}
              {...decimal}
            />
          </Fieldset>

          <Text size="xs" c="dimmed">
            Enter any combination. Weight and height are also saved to Vitals.
            Growth charts use only the heights entered here.
          </Text>

          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={!hasValue} loading={saving}>
              Save
            </Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  );
}
