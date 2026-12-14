import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ActionIcon,
  Alert,
  Anchor,
  Badge,
  Button,
  Center,
  Container,
  Group,
  Loader,
  Modal,
  Paper,
  ScrollArea,
  SegmentedControl,
  Stack,
  Table,
  Tabs,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { IconPencil, IconPlus, IconTrash } from '@tabler/icons-react';
import { useCurrentPatient } from '../hooks/useGlobalData';
import GrowthChart, { DAYS_PER_MONTH } from './GrowthChart';
import MeasurementForm from './MeasurementForm';
import SexPrompt from './SexPrompt';
import {
  deleteHead,
  deleteHeight,
  errorMessage,
  getSummary,
  setSex,
  updateHead,
  updateHeight,
} from './growthApi';
import { cmToIn, formatPercentile, inToCm, kgToLbOz } from './units';
import useGrowthUnits from './useGrowthUnits';

const WHO_MAX_DAYS = 730;
const DASH = '—';

const CHART_NAMES = {
  who_wfa: 'WHO weight-for-age',
  who_lhfa: 'WHO length-for-age',
  who_hcfa: 'WHO head circumference',
  who_wfl: 'WHO weight-for-length',
  cdc_wtage: 'CDC weight-for-age',
  cdc_statage: 'CDC stature-for-age',
  cdc_bmiage: 'CDC BMI-for-age',
};

const FLAG_TEXT = {
  low: 'below 3rd percentile',
  high: 'above 97th percentile',
};

export function formatAge(ageDays) {
  if (ageDays == null) return DASH;
  if (ageDays < 30) return `${ageDays}d`;
  const months = Math.floor(ageDays / DAYS_PER_MONTH);
  const y = Math.floor(months / 12);
  const m = months % 12;
  return y > 0 ? `${y}y ${m}m` : `${m}m`;
}

const trim = n => String(Math.round(n * 10) / 10);

export function formatValue(measure, v, imperial) {
  if (v == null) return DASH;
  if (measure === 'weight' || measure === 'wfl') {
    if (!imperial) return `${(Math.round(v * 100) / 100).toFixed(2)} kg`;
    const { lb, oz } = kgToLbOz(v);
    return `${lb} lb ${trim(oz)} oz`;
  }
  if (measure === 'height' || measure === 'head') {
    return imperial ? `${trim(cmToIn(v))} in` : `${trim(v)} cm`;
  }
  return `${trim(v)} kg/m²`;
}

function FlagBadge({ flag }) {
  if (!flag) return null;
  return (
    <Badge color="gray" variant="light" size="sm">
      {FLAG_TEXT[flag]}
    </Badge>
  );
}

function ScoreText({ score }) {
  if (!score) return <>{DASH}</>;
  return (
    <Group gap={6} wrap="wrap">
      <span>{formatPercentile(score.percentile)}</span>
      <FlagBadge flag={score.flag} />
    </Group>
  );
}

function SummaryTable({ summary, imperial, young }) {
  const rows = [
    ['weight', 'Weight'],
    ['height', young ? 'Length' : 'Height'],
    ['head', 'Head'],
    young ? ['wfl', 'Weight-for-length'] : ['bmi', 'BMI'],
  ];
  return (
    <Table withTableBorder>
      <Table.Thead>
        <Table.Tr>
          <Table.Th>Measure</Table.Th>
          <Table.Th>Latest</Table.Th>
          <Table.Th>Percentile</Table.Th>
          <Table.Th>Chart</Table.Th>
        </Table.Tr>
      </Table.Thead>
      <Table.Tbody>
        {rows.map(([key, label]) => {
          const pt = summary.latest?.[key];
          const chart = pt?.score ? CHART_NAMES[pt.score.chart] : null;
          return (
            <Table.Tr key={key}>
              <Table.Td>{label}</Table.Td>
              <Table.Td>{formatValue(key, pt?.value, imperial)}</Table.Td>
              <Table.Td>
                <ScoreText score={pt?.score} />
              </Table.Td>
              <Table.Td>
                {chart
                  ? key === 'head'
                    ? `${chart} (charted to age 5)`
                    : chart
                  : DASH}
              </Table.Td>
            </Table.Tr>
          );
        })}
      </Table.Tbody>
    </Table>
  );
}

// Growth-owned readings (head, height) can be edited or deleted here.
const EDITABLE = {
  head: { idKey: 'head_measurement_id', valueKey: 'head_cm', label: 'head circumference' },
  height: { idKey: 'height_measurement_id', valueKey: 'height_cm', label: 'height' },
};

function RowActions({ kind, row, onEdit, onDelete }) {
  const { label, idKey } = EDITABLE[kind];
  if (row[idKey] == null) return null;
  return (
    <Group gap={0} wrap="nowrap">
      <ActionIcon size="sm" variant="subtle" aria-label={`Edit ${label} measurement`} onClick={() => onEdit(kind, row)}>
        <IconPencil size={14} />
      </ActionIcon>
      <ActionIcon size="sm" variant="subtle" color="red" aria-label={`Delete ${label} measurement`} onClick={() => onDelete(kind, row)}>
        <IconTrash size={14} />
      </ActionIcon>
    </Group>
  );
}

function ScoreCell({ measure, value, score, imperial, actions }) {
  if (value == null) return DASH;
  return (
    <Stack gap={2}>
      <Group gap={4} wrap="nowrap">
        <Text size="sm">{formatValue(measure, value, imperial)}</Text>
        {actions}
      </Group>
      <Text size="xs" c="dimmed" component="div">
        <ScoreText score={score} />
        {score ? ` · z ${(Math.round(score.z * 100) / 100).toFixed(2)}` : ''}
      </Text>
    </Stack>
  );
}

function HistoryTable({ rows, imperial, young, onEdit, onDelete }) {
  const sorted = [...rows].sort((a, b) => b.measured_on.localeCompare(a.measured_on));
  return (
    <ScrollArea>
      <Table withTableBorder miw={640}>
        <Table.Thead>
          <Table.Tr>
            <Table.Th>Date</Table.Th>
            <Table.Th>Age</Table.Th>
            <Table.Th>Weight</Table.Th>
            <Table.Th>{young ? 'Length' : 'Height'}</Table.Th>
            <Table.Th>Head</Table.Th>
            <Table.Th>{young ? 'Weight-for-length' : 'BMI'}</Table.Th>
            <Table.Th />
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {sorted.map(r => (
            <Table.Tr key={r.measured_on}>
              <Table.Td>{r.measured_on}</Table.Td>
              <Table.Td>{formatAge(r.age_days)}</Table.Td>
              <Table.Td>
                <ScoreCell measure="weight" value={r.weight_kg} score={r.scores?.weight} imperial={imperial} />
              </Table.Td>
              <Table.Td>
                <ScoreCell
                  measure="height"
                  value={r.height_cm}
                  score={r.scores?.height}
                  imperial={imperial}
                  actions={<RowActions kind="height" row={r} onEdit={onEdit} onDelete={onDelete} />}
                />
              </Table.Td>
              <Table.Td>
                <ScoreCell
                  measure="head"
                  value={r.head_cm}
                  score={r.scores?.head}
                  imperial={imperial}
                  actions={<RowActions kind="head" row={r} onEdit={onEdit} onDelete={onDelete} />}
                />
              </Table.Td>
              <Table.Td>
                {young ? (
                  r.scores?.wfl ? <ScoreText score={r.scores.wfl} /> : DASH
                ) : (
                  <ScoreCell measure="bmi" value={r.bmi} score={r.scores?.bmi} imperial={imperial} />
                )}
              </Table.Td>
              <Table.Td>
                {r.vitals_ids?.length > 0 && (
                  <Anchor component={Link} to="/vitals" size="sm">
                    Vitals
                  </Anchor>
                )}
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </ScrollArea>
  );
}

function EditModal({ edit, imperial, patientId, onClose, onSaved }) {
  const [value, setValue] = useState('');
  const [date, setDate] = useState('');
  const [saving, setSaving] = useState(false);
  const kind = edit?.kind;
  const row = edit?.row;
  const meta = kind ? EDITABLE[kind] : null;

  useEffect(() => {
    if (row && meta) {
      const cm = row[meta.valueKey];
      setDate(row.measured_on);
      setValue(cm == null ? '' : String(Math.round((imperial ? cmToIn(cm) : cm) * 100) / 100));
    }
  }, [row, meta, imperial]);

  const n = parseFloat(String(value).replace(',', '.'));
  const valid = Number.isFinite(n) && n > 0 && !!date;

  const save = async () => {
    setSaving(true);
    try {
      const cm = imperial ? inToCm(n) : n;
      if (kind === 'head') {
        await updateHead(patientId, row.head_measurement_id, { head_cm: cm, measured_on: date });
      } else {
        await updateHeight(patientId, row.height_measurement_id, { height_cm: cm, measured_on: date });
      }
      onSaved();
      onClose();
    } catch (err) {
      notifications.show({
        color: 'red',
        message: errorMessage(err, `Could not update the ${meta.label} measurement`),
      });
    } finally {
      setSaving(false);
    }
  };

  const title = kind === 'height' ? 'Edit height' : 'Edit head circumference';
  const unit = imperial ? 'inches' : 'cm';
  return (
    <Modal opened={!!edit} onClose={onClose} title={title}>
      <Stack>
        <TextInput label="Date" type="date" value={date} onChange={e => setDate(e.currentTarget.value)} />
        <TextInput
          label={kind === 'height' ? `Height (${unit})` : `Head (${unit})`}
          inputMode="decimal"
          value={value}
          onChange={e => setValue(e.currentTarget.value)}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button disabled={!valid} loading={saving} onClick={save}>Save</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

export default function GrowthPage() {
  const { patient, loading: patientLoading } = useCurrentPatient();
  const patientId = patient?.id;
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState(false);
  const [formOpen, setFormOpen] = useState(false);
  const [edit, setEdit] = useState(null);
  const [tab, setTab] = useState('weight');
  const [units, setUnits] = useGrowthUnits();
  const imperial = units === 'imperial';

  const load = useCallback(async () => {
    if (!patientId) return;
    try {
      setSummary(await getSummary(patientId));
      setError(false);
    } catch {
      setError(true);
    }
  }, [patientId]);

  useEffect(() => {
    setSummary(null);
    load();
  }, [load]);

  const chooseSex = async sex => {
    try {
      await setSex(patientId, sex);
      await load();
    } catch {
      notifications.show({ color: 'red', message: 'Could not save the chart choice' });
    }
  };

  const remove = async (kind, row) => {
    const { label, idKey } = EDITABLE[kind];
    if (!window.confirm(`Delete this ${label} measurement?`)) return;
    try {
      await (kind === 'head' ? deleteHead : deleteHeight)(patientId, row[idKey]);
      await load();
    } catch (err) {
      notifications.show({
        color: 'red',
        message: errorMessage(err, 'Could not delete the measurement'),
      });
    }
  };

  if (patientLoading || (patientId && !summary && !error)) {
    return (
      <Center h={240}>
        <Loader />
      </Center>
    );
  }
  if (!patientId) {
    return (
      <Container size="md" py="md">
        <Alert color="gray">Select a patient to see growth charts.</Alert>
      </Container>
    );
  }
  if (error || !summary) {
    return (
      <Container size="md" py="md">
        <Alert color="red">Growth data could not be loaded.</Alert>
      </Container>
    );
  }
  if (!summary.eligible) {
    return (
      <Container size="md" py="md">
        <Alert color="gray">Growth charts are only available for patients under 20 years old.</Alert>
      </Container>
    );
  }

  const young = summary.age_days <= WHO_MAX_DAYS;
  const activeTab = (tab === 'bmi' && young) || (tab === 'wfl' && !young) ? 'weight' : tab;

  return (
    <Container size="md" py="md">
      <Stack gap="md">
        <Group justify="space-between" align="center" wrap="wrap">
          <Title order={2}>
            Growth: {patient.first_name} ({formatAge(summary.age_days)})
          </Title>
          <Group gap="sm">
            <SegmentedControl
              size="xs"
              aria-label="Units"
              value={units}
              onChange={setUnits}
              data={[
                { value: 'imperial', label: 'lb / in' },
                { value: 'metric', label: 'kg / cm' },
              ]}
            />
            {summary.sex && (
              <Button leftSection={<IconPlus size={16} />} onClick={() => setFormOpen(true)}>
                Add measurement
              </Button>
            )}
          </Group>
        </Group>

        {!summary.sex ? (
          <SexPrompt name={patient.first_name} onChoose={chooseSex} />
        ) : (
          <>
            <Paper withBorder p="sm">
              <ScrollArea>
                <SummaryTable summary={summary} imperial={imperial} young={young} />
              </ScrollArea>
            </Paper>

            <Tabs value={activeTab} onChange={setTab}>
              <ScrollArea type="never">
                <Tabs.List style={{ flexWrap: 'nowrap' }}>
                  <Tabs.Tab value="weight">Weight</Tabs.Tab>
                  <Tabs.Tab value="height">{young ? 'Length' : 'Height'}</Tabs.Tab>
                  <Tabs.Tab value="head">Head</Tabs.Tab>
                  {young ? (
                    <Tabs.Tab value="wfl">Weight-for-length</Tabs.Tab>
                  ) : (
                    <Tabs.Tab value="bmi">BMI</Tabs.Tab>
                  )}
                </Tabs.List>
              </ScrollArea>
              <Tabs.Panel value={activeTab} pt="md">
                <GrowthChart
                  key={activeTab}
                  measure={activeTab}
                  sex={summary.sex}
                  ageDays={summary.age_days}
                  history={summary.history}
                  units={units}
                />
              </Tabs.Panel>
            </Tabs>

            <Title order={4}>History</Title>
            {summary.history.length === 0 ? (
              <Text c="dimmed">No measurements yet.</Text>
            ) : (
              <HistoryTable
                rows={summary.history}
                imperial={imperial}
                young={young}
                onEdit={(kind, row) => setEdit({ kind, row })}
                onDelete={remove}
              />
            )}
            <Text size="xs" c="dimmed">
              Growth charts use the heights entered in this Growth tab. To correct a
              height, edit it here: changes made in Vitals do not reach the charts.
            </Text>
          </>
        )}
      </Stack>

      <MeasurementForm
        opened={formOpen}
        onClose={() => setFormOpen(false)}
        onSaved={load}
        patientId={patientId}
        birthDate={patient.birth_date}
      />
      <EditModal
        edit={edit}
        imperial={imperial}
        patientId={patientId}
        onClose={() => setEdit(null)}
        onSaved={load}
      />
    </Container>
  );
}
