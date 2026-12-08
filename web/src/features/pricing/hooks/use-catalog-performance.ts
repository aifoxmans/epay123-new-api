/*
Copyright (C) 2023-2026 QuantumNous

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU Affero General Public License as
published by the Free Software Foundation, either version 3 of the
License, or (at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License
along with this program. If not, see <https://www.gnu.org/licenses/>.

For commercial licensing, please contact support@quantumnous.com
*/
import { useQuery } from '@tanstack/react-query'
import { useMemo } from 'react'

import { getPerfMetricsSummary } from '@/features/performance-metrics/api'
import type { SuccessRatePoint } from '@/features/performance-metrics/types'
import { requireServerSuccess } from '@/lib/server-error-message'

import type { ModelPerfBadgeData } from '../components/model-perf-badge'
import type { PricingModel } from '../types'

// The summary endpoint accepts at most 50 recent_model parameters per request.
const RECENT_MODEL_LIMIT = 50

export function useCatalogPerformance(models: PricingModel[]) {
  const names = useMemo(() => models.map((model) => model.model_name), [models])
  // Passing recent_model also extends the backend's per-model averaging window.
  // Fetch the fixed 24-hour window once, independently of each page's history.
  const summary = useQuery({
    queryKey: ['perf-metrics-summary', 24],
    queryFn: async () => requireServerSuccess(await getPerfMetricsSummary(24)),
    enabled: names.length > 0,
    staleTime: 60_000,
    refetchInterval: 60_000,
    retry: false,
  })
  const history = useQuery({
    queryKey: ['perf-metrics-summary', 24, names],
    queryFn: async () => {
      const requests = []
      for (let start = 0; start < names.length; start += RECENT_MODEL_LIMIT) {
        requests.push(
          getPerfMetricsSummary(
            24,
            names.slice(start, start + RECENT_MODEL_LIMIT)
          ).then(requireServerSuccess)
        )
      }
      const summaries = await Promise.all(requests)
      const series: Record<string, SuccessRatePoint[]> = {}
      for (const response of summaries) {
        Object.assign(series, response.data.recent_success_series)
      }
      return series
    },
    enabled: names.length > 0,
    staleTime: 60_000,
    refetchInterval: 60_000,
    retry: false,
  })

  return useMemo(() => {
    const result = new Map<string, ModelPerfBadgeData>()
    const data = summary.data?.data
    if (!data) return result
    const observed = new Map(
      (data.models ?? []).map((row) => [row.model_name, row])
    )
    for (const model of models) {
      const row = observed.get(model.model_name)
      result.set(model.model_name, {
        ...row,
        window_start: data.window_start,
        window_end: data.window_end,
        recent_success_series:
          history.data?.[model.model_name] ?? row?.recent_success_series,
        exampleModel: row ? undefined : model,
      })
    }
    return result
  }, [models, summary.data, history.data])
}
