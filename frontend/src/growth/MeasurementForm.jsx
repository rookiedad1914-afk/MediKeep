import { useEffect, useMemo, useRef, useState } from 'react';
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
import { addMeasurement, errorMessage } from './growthApi';
import { cmToIn, inToCm, kgToLbOz, lbOzToKg } from './units';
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

// Display a converted value without float noise (76 cm -> '29.92').
const show = n => String(Math.round(n * 100) / 100);
const convertLength = (s, toImperial) => {
  const n = toNumber(s);
  if (n === null) return s;
  return show(toImperial ? cmToIn(n) : inToCm(n));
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

  // Convert what is already typed when the unit system changes (from this
  // toggle or the page's), so 76 cm never gets submitted as 76 in.
  const shownUnits = useRef(units);
  useEffect(() => {
    if (shownUnits.current === units) return;
    shownUnits.current = units;
    const toImperial = units === 'imperial';
    setHeight(h => convertLength(h, toImperial));
    setHead(h => convertLength(h, toImperial));
    if (toImperial) {
      const k = toNumber(kg);
      if (k !== null) {
        const { lb: l, oz: o } = kgToLbOz(k);
        setLb(String(l));
        setOz(show(o));
      }
    } else if (toNumber(lb) !== null || toNumber(oz) !== null) {
      setKg(show(lbOzToKg(toNumber(lb) ?? 0, toNumber(oz) ?? 0)));
    }
  }, [units]); // eslint-disable-line react-hooks/exhaustive-deps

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
    // Unrounded: the backend stores the value as entered (converted to cm).
    if (h !== null) out.height_cm = imperial ? inToCm(h) : h;
    if (hd !== null) out.head_cm = imperial ? inToCm(hd) : hd;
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
      notifications.show({
        color: 'red',
        message: errorMessage(err, 'Could not save the measurement'),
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
            Growth charts use only the heights entered here: correct a height in
            the Growth tab (edits in Vitals do not change the charts). One head
            and one height per day; edit the existing one to change it.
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
