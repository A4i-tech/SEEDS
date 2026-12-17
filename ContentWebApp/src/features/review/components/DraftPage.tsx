import { Stack } from '@mantine/core';
import { forwardRef, useImperativeHandle, useRef, useState } from 'react';
import { placedFigures } from '../utils/remediationFigures';
import { FigureTray } from './FigureTray';
import { MarkdownEditor, type MarkdownEditorHandle } from './MarkdownEditor';

export type DraftPageHandle = MarkdownEditorHandle;

interface DraftPageProps {
  jobId: string;
  page: number;
  markdown: string;
  ariaLabel: string;
  onChange: (markdown: string) => void;
}

export const DraftPage = forwardRef<DraftPageHandle, DraftPageProps>(function DraftPage(
  { jobId, page, markdown, ariaLabel, onChange },
  ref,
) {
  const [current, setCurrent] = useState(markdown);
  const editor = useRef({} as MarkdownEditorHandle);
  useImperativeHandle(ref, () => editor.current);
  const handle = (next: string) => {
    setCurrent(next);
    onChange(next);
  };

  return (
    <Stack gap="md">
      <MarkdownEditor ref={editor} jobId={jobId} value={markdown} ariaLabel={ariaLabel} onChange={handle} />
      <FigureTray
        jobId={jobId}
        page={page}
        placed={placedFigures(current)}
        onAdd={(record) => editor.current.insertFigure(record.image_name, record.alt_text)}
      />
    </Stack>
  );
});
