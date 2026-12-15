import { useMutation, useQuery } from '@tanstack/react-query';
import { useAuthStore } from '@features/auth/store/useAuthStore';
import { notifyApiError } from '@shared/utils/notifyApiError';
import { getDeviceTypes, getPushStatus, pushToDevice } from '../api/push';
import { pushKeys } from '../types/push.types';
import type { PushReply } from '../types/push.types';

export function useDeviceTypes() {
  const status = useAuthStore((s) => s.status);
  return useQuery({
    queryKey: pushKeys.deviceTypes,
    queryFn: getDeviceTypes,
    enabled: status === 'authenticated',
  });
}

export function usePushToDevice() {
  return useMutation({ mutationFn: pushToDevice, onError: notifyApiError });
}

export function usePushStatus(reply: PushReply) {
  return useQuery({
    queryKey: pushKeys.status(reply.source_id),
    queryFn: () => getPushStatus(reply.source_id),
    initialData: reply,
    refetchInterval: (query) => (query.state.data?.status === 'PROCESSING' ? 5000 : false),
  });
}
