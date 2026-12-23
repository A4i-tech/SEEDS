import { useQuery } from '@tanstack/react-query';
import { getAltRecords, reviewKeys, type AltRecord } from '../api/review';

export function useAltRecords(jobId: string) {
  return useQuery({ queryKey: reviewKeys.alt(jobId), queryFn: () => getAltRecords(jobId), initialData: [] as AltRecord[] });
}
