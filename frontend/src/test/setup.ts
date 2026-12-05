import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterAll, afterEach, beforeAll } from 'vitest'
import { server } from '../mocks/node'

beforeAll(() => {
  server.listen({ onUnhandledFrame: 'error' })
})

afterEach(() => {
  // globals: false nên Testing Library không tự dọn DOM giữa các test.
  cleanup()
  server.resetHandlers()
})

afterAll(() => {
  server.close()
})
