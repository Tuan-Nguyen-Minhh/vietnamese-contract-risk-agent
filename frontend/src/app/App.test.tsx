import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from './App'

describe('App', () => {
  it('render nút "Rà soát mới"', () => {
    render(<App />)
    expect(screen.getByRole('button', { name: 'Rà soát mới' })).toBeInTheDocument()
  })
})
