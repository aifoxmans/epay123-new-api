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
import { useTranslation } from 'react-i18next'

import { StaticDataTable } from '@/components/data-table'
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from '@/components/ui/accordion'
import {
  formatLatency,
  formatThroughput,
  formatUptimePct,
} from '@/features/performance-metrics/lib/format'
import { toIntlLocale } from '@/i18n/languages'
import { formatNumber } from '@/lib/format'

import { hashStringToSeed, randomIntInRange, seededRandom } from '../lib/seed'
import type { PricingModel } from '../types'

export function ModelPerformanceExample(props: {
  model: Pick<PricingModel, 'model_name' | 'supported_endpoint_types'>
}) {
  const { t, i18n } = useTranslation()
  const locale = toIntlLocale(i18n.resolvedLanguage || i18n.language)
  const image =
    props.model.supported_endpoint_types?.includes('image-generation')
  const random = seededRandom(hashStringToSeed(props.model.model_name))
  const samples = [1, 2, 3].map((batch) => ({
    batch,
    success: randomIntInRange(random, 98, 100),
    latencyMs: 10 * randomIntInRange(random, 200, 800),
  }))
  const title = t('Simulated performance examples')

  return (
    <Accordion className='mt-4 rounded-lg border px-4'>
      <AccordionItem value='examples'>
        <AccordionTrigger>{title}</AccordionTrigger>
        <AccordionContent>
          <p className='text-muted-foreground text-sm'>
            {image
              ? t(
                  'Each row simulates 100 requests with one image per successful response.'
                )
              : t(
                  'Each row simulates 100 requests with 128 output tokens per successful response.'
                )}
          </p>
          <StaticDataTable
            tableProps={{ 'aria-label': title }}
            data={samples}
            getRowKey={(row) => row.batch}
            columns={[
              {
                id: 'batch',
                header: t('Example'),
                cell: (row) => formatNumber(row.batch, locale),
              },
              {
                id: 'success',
                header: t('Success rate'),
                cell: (row) => formatUptimePct(row.success),
              },
              {
                id: 'latency',
                header: t('Average latency'),
                cell: (row) => formatLatency(row.latencyMs),
              },
              {
                id: 'throughput',
                header: t('Throughput'),
                cell: (row) =>
                  image
                    ? t('{{rate}} images/min', {
                        rate: formatNumber(60_000 / row.latencyMs, locale),
                      })
                    : formatThroughput(128_000 / row.latencyMs),
              },
            ]}
          />
        </AccordionContent>
      </AccordionItem>
    </Accordion>
  )
}
