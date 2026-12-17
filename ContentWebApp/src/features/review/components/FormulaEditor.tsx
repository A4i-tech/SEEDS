import { Button, Group, Modal, Stack, Textarea } from '@mantine/core';
import katex from 'katex';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

export function FormulaEditor({
  latex,
  displayMode,
  onSave,
  onClose,
}: {
  latex: string;
  displayMode: boolean;
  onSave: (latex: string) => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const [draft, setDraft] = useState(latex);
  return (
    <Modal opened onClose={onClose} title={t('review.formula.edit')}>
      <Stack gap="md">
        <Textarea
          label={t('review.formula.latex')}
          value={draft}
          onChange={(e) => setDraft(e.currentTarget.value)}
          autosize
          minRows={2}
          ff="monospace"
          data-autofocus
        />
        <div dangerouslySetInnerHTML={{ __html: katex.renderToString(draft, { displayMode, throwOnError: false }) }} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('dialog.cancel')}
          </Button>
          <Button onClick={() => onSave(draft)}>{t('review.formula.save')}</Button>
        </Group>
      </Stack>
    </Modal>
  );
}
