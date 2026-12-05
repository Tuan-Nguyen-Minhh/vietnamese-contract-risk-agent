import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { ROLE_LABELS, type RoleCode } from '../../lib/events'
import { RolePicker } from './RolePicker'

describe('RolePicker', () => {
  it('hiện đủ mọi vai trò, "Để agent đoán" ở cuối', () => {
    render(<RolePicker value="auto" onChange={() => {}} />)
    const chips = screen.getAllByRole('button')
    expect(chips).toHaveLength(Object.keys(ROLE_LABELS).length)
    expect(chips.at(-1)).toHaveTextContent('Để agent đoán')
  })

  it('chỉ chip đang chọn có aria-pressed="true"', () => {
    render(<RolePicker value="ben_mua" onChange={() => {}} />)
    expect(screen.getByRole('button', { name: 'Bên mua' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'Để agent đoán' })).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getAllByRole('button', { pressed: true })).toHaveLength(1)
  })

  it('bấm chip gọi onChange với mã vai trò', async () => {
    const onChange = vi.fn<(v: RoleCode) => void>()
    render(<RolePicker value="auto" onChange={onChange} />)
    await userEvent.click(screen.getByRole('button', { name: 'Người lao động' }))
    expect(onChange).toHaveBeenCalledWith('nguoi_lao_dong')
  })
})
