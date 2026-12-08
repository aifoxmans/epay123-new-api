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
import { memo, useMemo } from 'react'
import { useTranslation } from 'react-i18next'

import { Badge } from '@/components/ui/badge'
import {
  formatLatency,
  formatThroughput,
  getSuccessRateDotClass,
} from '@/features/performance-metrics/lib/format'
import type { SuccessRatePoint } from '@/features/performance-metrics/types'
import { toIntlLocale } from '@/i18n/languages'
import { cn } from '@/lib/utils'

import {
  getPerformanceExamples,
  type ExampleModel,
} from '../lib/performance-examples'

export type ModelPerfBadgeData = {
  window_start?: number
  window_end?: number
  avg_latency_ms?: number
  success_rate?: number
  avg_tps?: number
  exampleModel?: ExampleModel
  recent_success_series?: SuccessRatePoint[]
}

export interface ModelPerfBadgeProps extends React.HTMLAttributes<HTMLDivElement> {
  perf: ModelPerfBadgeData | undefined
}

const STATUS_SAMPLE_LIMIT = 24

function StatusStrip({
  samples,
  label,
}: {
  samples: { key: number; rate: number }[]
  label: string
}) {
  return (
    <div
      role='img'
      aria-label={label}
      title={label}
      className='flex h-3 items-center gap-px'
    >
      {samples.length ? (
        samples.map(({ key, rate }) => (
          <span
            key={key}
            aria-hidden
            className={cn(
              'h-full w-[3px] shrink-0 rounded-xs',
              getSuccessRateDotClass(rate)
            )}
          />
        ))
      ) : (
        <span className='text-muted-foreground'>—</span>
      )}
    </div>
  )
}

export const ModelPerfBadge = memo(function ModelPerfBadge(
  props: ModelPerfBadgeProps
) {
  const { t, i18n } = useTranslation()
  const examples = props.perf?.exampleModel
    ? getPerformanceExamples(
        props.perf.exampleModel,
        toIntlLocale(i18n.resolvedLanguage || i18n.language),
        t
      )
    : undefined
  const sample = examples?.[0]
  const latencyText = formatLatency(
    sample?.latencyMs ?? props.perf?.avg_latency_ms ?? 0
  )
  const throughputText = (
    sample?.throughput ?? formatThroughput(props.perf?.avg_tps ?? 0)
  ).replace(' t/s', 't/s')
  const throughputDisplay = throughputText === '—' ? '—t/s' : throughputText
  const noSuccess = props.perf?.success_rate === 0 && props.perf.avg_tps === 0
  const successRate = sample?.success ?? props.perf?.success_rate
  const hasSuccessRate =
    successRate != null &&
    Number.isFinite(successRate) &&
    successRate >= 0 &&
    successRate <= 100
  const statusSamples = useMemo(
    () =>
      (props.perf?.recent_success_series ?? [])
        .filter(
          (point) =>
            Number.isFinite(point.ts) &&
            Number.isFinite(point.success_rate) &&
            point.success_rate >= 0 &&
            point.success_rate <= 100
        )
        .sort((a, b) => a.ts - b.ts)
        .slice(-STATUS_SAMPLE_LIMIT)
        .map((point) => ({ key: point.ts, rate: point.success_rate })),
    [props.perf?.recent_success_series]
  )
  const displayedSamples =
    examples?.map((item) => ({ key: item.batch, rate: item.success })) ??
    statusSamples
  const statusLabel =
    displayedSamples.length > 0
      ? t('Success rate')
      : t('No performance data available')

  return (
    <div
      aria-label={
        sample
          ? t('Simulated performance examples')
          : t('Performance metrics for the last 24 hours')
      }
      className={cn(
        'flex w-full min-w-0 flex-wrap items-center justify-between gap-2',
        props.className
      )}
    >
      <div className='flex min-w-0 flex-col gap-1.5'>
        {sample && (
          <Badge variant='outline' className='text-xs'>
            {t('Simulated data')}
          </Badge>
        )}
        <dl className='flex min-w-0 flex-wrap items-start gap-x-4 gap-y-1 text-xs tabular-nums'>
          <div className='w-24 shrink-0'>
            <dt
              title={
                sample
                  ? t('Simulated data')
                  : t(
                      'Success rate excludes business rejections and includes the current partial hour.'
                    )
              }
              className='text-muted-foreground flex items-center justify-between gap-1 text-[11px] leading-4'
            >
              <span>{t('Status')}</span>
              <span className='font-mono'>
                {hasSuccessRate ? `${successRate.toFixed(2)}%` : '—'}
              </span>
            </dt>
            <dd className='mt-1'>
              <StatusStrip samples={displayedSamples} label={statusLabel} />
            </dd>
          </div>
          <div title={t('Average latency')} className='shrink-0'>
            <dt className='text-muted-foreground text-[11px] leading-4'>
              {t('Latency short')}
            </dt>
            <dd className='mt-1 font-mono whitespace-nowrap'>
              {latencyText === '—' ? '—s' : latencyText}
            </dd>
          </div>
          <div title={t('Throughput')} className='min-w-0'>
            <dt className='text-muted-foreground text-[11px] leading-4'>
              {t('Throughput short')}
            </dt>
            <dd
              className={cn(
                'mt-1',
                noSuccess
                  ? 'max-w-24 whitespace-normal'
                  : 'font-mono whitespace-nowrap'
              )}
            >
              {noSuccess ? t('No successful requests') : throughputDisplay}
            </dd>
          </div>
        </dl>
        {sample && statusSamples.length > 0 && (
          <div className='text-muted-foreground flex items-center gap-2 text-xs'>
            <span>{t('Historical success rate')}</span>
            <StatusStrip
              samples={statusSamples}
              label={t('Historical success rate')}
            />
          </div>
        )}
      </div>
      {props.children}
    </div>
  )
})
