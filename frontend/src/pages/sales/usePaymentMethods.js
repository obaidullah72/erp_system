import { useCallback } from 'react'
import { useResource } from '../../hooks/useResource'
import { api } from '../../lib/axios'

export function usePaymentMethods(enabled) {
  const load = useCallback(async (signal) => (await api.get('/payments/methods', { signal })).data, [])
  return useResource(load, enabled)
}
