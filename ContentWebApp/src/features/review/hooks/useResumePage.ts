import { useState } from 'react';
import { loadResumePage, saveResumePage } from '@shared/services/resumePages';

export function useResumePage(jobId: string, pageCount: number) {
  const [page, setPage] = useState(() => loadResumePage(jobId));

  const setAndSave = (idx: number) => {
    saveResumePage(jobId, idx);
    setPage(idx);
  };

  return [Math.min(page, Math.max(pageCount - 1, 0)), setAndSave] as const;
}
