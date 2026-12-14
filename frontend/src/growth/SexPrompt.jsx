import { useState } from 'react';
import { Alert, Button, Group, Stack, Text } from '@mantine/core';

export default function SexPrompt({ name, onChoose }) {
  const [busy, setBusy] = useState(false);

  const choose = async sex => {
    setBusy(true);
    try {
      await onChoose(sex);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Alert color="gray" title="Which growth charts should be used?">
      <Stack gap="sm">
        <Text size="sm">
          Growth charts have separate curves for boys and girls. Choose the set
          to use for {name || 'this patient'}. This is only used to pick the
          chart; it does not change the patient record.
        </Text>
        <Group>
          <Button loading={busy} onClick={() => choose('M')}>
            Boys charts
          </Button>
          <Button loading={busy} variant="light" onClick={() => choose('F')}>
            Girls charts
          </Button>
        </Group>
      </Stack>
    </Alert>
  );
}
