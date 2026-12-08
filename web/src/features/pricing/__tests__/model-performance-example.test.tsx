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
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it } from 'vitest'

import { ModelPerformanceExample } from '../components/model-performance-example'

it.each([
  ['gpt-6.2-sol', 'openai', 't/s'],
  ['gpt-image-2', 'image-generation', 'images/min'],
])(
  'separates the simulated rates for %s from measured performance',
  async (name, endpoint, unit) => {
    const user = userEvent.setup()
    render(
      <ModelPerformanceExample
        model={{ model_name: name, supported_endpoint_types: [endpoint] }}
      />
    )
    const toggle = screen.getByRole('button', {
      name: 'Simulated performance examples',
    })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    await user.click(toggle)
    const table = await screen.findByRole('table', {
      name: 'Simulated performance examples',
    })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(3)
    for (const row of rows) {
      const [, success, latency, throughput] = within(row).getAllByRole('cell')
      const percent = Number.parseFloat(success.textContent ?? '')
      const seconds = Number.parseFloat(latency.textContent ?? '')
      expect(percent).toBeGreaterThanOrEqual(98)
      expect(percent).toBeLessThanOrEqual(100)
      expect(seconds).toBeGreaterThanOrEqual(2)
      expect(seconds).toBeLessThanOrEqual(8)
      expect(throughput).toHaveTextContent(unit)
      const rate = Number.parseFloat(throughput.textContent ?? '')
      expect(rate).toBeCloseTo((unit === 't/s' ? 128 : 60) / seconds, 1)
    }
  }
)
