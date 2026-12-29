const PREFIX = 'remediate-page:';

export function loadResumePage(jobId: string): number {
  const page = Number(localStorage.getItem(PREFIX + jobId));
  return Number.isInteger(page) && page >= 0 ? page : 0;
}

export function saveResumePage(jobId: string, idx: number): void {
  localStorage.setItem(PREFIX + jobId, String(idx));
}

export function clearResumePage(jobId: string): void {
  localStorage.removeItem(PREFIX + jobId);
}

export function clearAllResumePages(): void {
  Object.keys(localStorage)
    .filter((key) => key.startsWith(PREFIX))
    .forEach((key) => localStorage.removeItem(key));
}
