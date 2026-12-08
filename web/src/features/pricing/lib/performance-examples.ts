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
import type { TFunction } from 'i18next'

import { formatThroughput } from '@/features/performance-metrics/lib/format'
import { formatNumber } from '@/lib/format'

import type { PricingModel } from '../types'
import { hashStringToSeed, randomIntInRange, seededRandom } from './seed'

export type ExampleModel = Pick<
  PricingModel,
  'model_name' | 'supported_endpoint_types'
>

export function getPerformanceExamples(
  model: ExampleModel,
  locale: string | undefined,
  t: TFunction
) {
  const image = model.supported_endpoint_types?.includes('image-generation')
  const random = seededRandom(hashStringToSeed(model.model_name))
  return [1, 2, 3].map((batch) => {
    const success = randomIntInRange(random, 98, 100)
    const latencyMs = 10 * randomIntInRange(random, 200, 800)
    const throughput = image
      ? t('{{rate}} images/min', {
          rate: formatNumber(60_000 / latencyMs, locale),
        })
      : formatThroughput(128_000 / latencyMs)
    return { batch, success, latencyMs, throughput }
  })
}
