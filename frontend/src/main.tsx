import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './app/App.tsx'

async function enableMocking(): Promise<void> {
  if (import.meta.env.VITE_USE_MOCK !== '1') return
  // MSW chỉ nạp trong chế độ mock, không đi kèm bundle production.
  const { worker } = await import('./mocks/browser')
  // Không in body request/response ra console (CLAUDE.md mục 7); request không có handler thì cho đi tiếp.
  await worker.start({ quiet: true, onUnhandledFrame: 'bypass' })
}

void enableMocking().then(() => {
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  )
})
