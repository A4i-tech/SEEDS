import { UnstyledButton } from '@mantine/core';
import katex from 'katex';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { FormulaEditor } from './FormulaEditor';

export function RawBlock({ markdown, onChange }: { markdown: string; onChange: (markdown: string) => void }) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const latex = markdown.slice(2, -2);
  return (
    <>
      <UnstyledButton
        aria-label={`${t('review.formula.edit')}: ${latex}`}
        onClick={() => setEditing(true)}
        dangerouslySetInnerHTML={{ __html: katex.renderToString(latex, { displayMode: true, throwOnError: false }) }}
      />
      {editing && (
        <FormulaEditor
          latex={latex}
          displayMode
          onSave={(next) => {
            onChange(`$$${next}$$`);
            setEditing(false);
          }}
          onClose={() => setEditing(false)}
        />
      )}
    </>
  );
}
