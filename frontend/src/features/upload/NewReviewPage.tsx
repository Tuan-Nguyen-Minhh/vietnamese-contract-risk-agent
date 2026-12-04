/**
 * Màn "Rà soát mới" (Task 7, spec frontend 5.1 và 5.5).
 *
 * - Chọn file .pdf/.docx, dán văn bản hoặc bấm một hợp đồng mẫu.
 * - Vai trò mặc định "Để agent đoán"; dùng lại `RolePicker`.
 * - Nút mẫu và nút "Rà soát" chỉ bấm được khi `useWakeState() === 'ready'`.
 *   Trang KHÔNG gọi `useServerWake` (do AppLayout đảm nhiệm).
 * - Upload bị khóa khi config chưa tải xong hoặc `upload_enabled === false`.
 * - Gặp 429 `quota_exhausted` thì hiện giờ reset, không điều hướng.
 * - Không ghi nội dung hợp đồng ra log (CLAUDE.md mục 7).
 */
import { useQuery } from '@tanstack/react-query'
import { useRef, useState, type ChangeEvent } from 'react'
import { useNavigate } from 'react-router'
import { useWakeState } from '../../app/useServerWake'
import { api, ApiError, type CreateSessionInput } from '../../lib/api'
import type { RoleCode } from '../../lib/events'
import { useRunStore } from '../chat/run-store'
import { useAppConfig, useCreateSession } from '../sessions/useSessions'
import { RolePicker } from './RolePicker'
import { validateFile } from './validate-file'

const MIN_PASTE_CHARS = 200
const QUOTA_MESSAGE = 'Demo đã hết lượt hôm nay'
const CONSENT_TEXT =
  'Nội dung sẽ được gửi tới LLM bên thứ ba và có thể được dùng để huấn luyện. Đừng upload hợp đồng thật.'

/** `HH:mm dd/MM` theo định dạng của backend (`resets_at` có offset +07:00). */
function formatResetAt(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${pad(date.getHours())}:${pad(date.getMinutes())} ${pad(date.getDate())}/${pad(date.getMonth() + 1)}`
}

export default function NewReviewPage() {
  const navigate = useNavigate()
  const ready = useWakeState() === 'ready'

  const { data: config } = useAppConfig()
  const { data: samples = [] } = useQuery({
    queryKey: ['samples'],
    queryFn: () => api.listSamples(),
  })
  const createSession = useCreateSession()
  const startRun = useRunStore((state) => state.startRun)

  const [role, setRole] = useState<RoleCode>('auto')
  const [file, setFile] = useState<File | null>(null)
  const [fileError, setFileError] = useState<string | null>(null)
  const [pasting, setPasting] = useState(false)
  const [text, setText] = useState('')
  const [consent, setConsent] = useState(false)
  const [quotaAt, setQuotaAt] = useState<string | null>(null)
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const submittingRef = useRef(false)

  const uploadLocked = config === undefined || config.upload_enabled === false
  const consentRequired = config?.upload_requires_consent === true
  const tooShort = pasting && text.trim().length < MIN_PASTE_CHARS
  const hasSource = pasting ? text.trim().length >= MIN_PASTE_CHARS : file !== null
  const busy = submitting || createSession.isPending

  const canSubmit =
    ready && !uploadLocked && hasSource && fileError === null &&
    !(consentRequired && !consent) && !busy

  function onPickFile(event: ChangeEvent<HTMLInputElement>): void {
    const picked = event.target.files?.[0]
    event.target.value = '' // cho phép chọn lại đúng file đó sau khi bỏ
    if (picked === undefined) return
    setQuotaAt(null)
    setSubmitError(null)
    const error = validateFile(picked, config?.upload_max_bytes ?? 2 * 1024 * 1024)
    if (error !== null) {
      setFile(null)
      setFileError(error)
      return
    }
    setFile(picked)
    setFileError(null)
  }

  /** Báo lỗi rút gọn; không đưa nội dung hợp đồng vào thông báo. */
  function showError(error: unknown): void {
    if (error instanceof ApiError && error.code === 'quota_exhausted') {
      setQuotaAt(error.resetsAt === undefined ? '' : formatResetAt(error.resetsAt))
      return
    }
    setSubmitError('Không tạo được phiên rà soát. Vui lòng thử lại.')
  }

  /** Lượt chạy có thể trả 429 sau khi đã điều hướng: quay lại màn này để báo lỗi. */
  function handleRunError(error: unknown): void {
    if (error instanceof ApiError && error.code === 'quota_exhausted') {
      showError(error)
      navigate('/')
    }
  }

  function beginSubmit(): boolean {
    if (submittingRef.current || busy) return false
    submittingRef.current = true
    setSubmitting(true)
    setQuotaAt(null)
    setSubmitError(null)
    return true
  }

  function endSubmit(): void {
    setSubmitting(false)
    submittingRef.current = false
  }

  async function submit(): Promise<void> {
    if (!canSubmit || !beginSubmit()) return
    const input: CreateSessionInput = { role }
    if (pasting) {
      input.text = text
    } else {
      if (file === null) {
        endSubmit()
        return
      }
      input.file = file
    }
    if (consentRequired) input.consent = true

    try {
      const { session_id: id } = await createSession.mutateAsync(input)
      // Điều hướng ngay để xem tiến trình; lượt chạy phát sau đó (Task 8).
      void startRun(id, { kind: 'initial' }).catch(handleRunError)
      navigate(`/s/${id}`)
    } catch (error) {
      showError(error)
    } finally {
      endSubmit()
    }
  }

  async function submitSample(sampleId: string): Promise<void> {
    if (!ready || !beginSubmit()) return
    try {
      const { session_id: id } = await createSession.mutateAsync({ sampleId, role: 'auto' })
      void startRun(id, { kind: 'initial' }).catch(handleRunError)
      navigate(`/s/${id}`)
    } catch (error) {
      showError(error)
    } finally {
      endSubmit()
    }
  }

  return (
    <main className="flex flex-1 items-center justify-center bg-ivory px-6 py-10">
      <section className="w-full max-w-[640px]">
        <h1 className="mb-1.5 font-serif text-[32px] font-medium leading-tight">
          Hợp đồng này có gì đáng lo?
        </h1>
        <p className="mb-6 text-sm text-ink-2">
          Tải hợp đồng lên. Agent tìm điều khoản sai luật và điều khoản bất lợi cho bạn.
        </p>

        <div className="rounded-2xl border border-line bg-white p-4">
          {config !== undefined && (
            <p className="mb-3 text-[13px] text-ink-2">
              Còn {config.quota.runs_left_today} lượt hôm nay
            </p>
          )}

          {quotaAt !== null && (
            <div role="alert" className="mb-3 rounded-lg bg-rose px-3 py-2 text-sm text-rose-ink">
              <p>{QUOTA_MESSAGE}</p>
              {quotaAt !== '' && <p>Giờ reset: {quotaAt}</p>}
            </div>
          )}
          {submitError !== null && (
            <div role="alert" className="mb-3 rounded-lg bg-rose px-3 py-2 text-sm text-rose-ink">
              {submitError}
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2">
            {file !== null ? (
              <span className="inline-flex items-center gap-2 rounded-[10px] bg-oat px-3 py-1.5 text-sm">
                <span aria-hidden="true">📄</span> {file.name}
                <button
                  type="button"
                  aria-label="Bỏ file"
                  onClick={() => {
                    setFile(null)
                    setFileError(null)
                  }}
                  className="px-1 text-ink-2 hover:text-ink"
                >
                  ✕
                </button>
              </span>
            ) : (
              <label className="flex w-full cursor-pointer flex-col items-center gap-1 rounded-xl border-[1.5px] border-dashed border-oat-2 bg-ivory px-5 py-6 text-center text-sm text-ink-2 hover:border-primary">
                <span>
                  <b className="text-ink">Kéo thả file vào đây hoặc bấm để chọn</b>
                </span>
                <span className="text-xs">.pdf, .docx, kể cả bản scan</span>
                <input
                  type="file"
                  accept=".pdf,.docx"
                  aria-label="Chọn file hợp đồng"
                  disabled={uploadLocked}
                  onChange={onPickFile}
                  className="sr-only"
                />
              </label>
            )}
            <button
              type="button"
              disabled={uploadLocked}
              onClick={() => setPasting((value) => !value)}
              className="rounded-[10px] border border-line bg-white px-3 py-1.5 text-[13px] text-ink hover:border-primary disabled:cursor-not-allowed disabled:opacity-45"
            >
              {pasting ? 'Upload file' : 'Dán văn bản'}
            </button>
          </div>

          {uploadLocked && (
            <p className="mt-3 text-[13px] text-ink-2">Bản demo hiện chỉ chạy hợp đồng mẫu</p>
          )}
          {fileError !== null && (
            <p role="alert" className="mt-2 text-sm text-rose-ink">
              {fileError}
            </p>
          )}

          {pasting && !uploadLocked && (
            <div className="mt-3">
              <textarea
                aria-label="Văn bản hợp đồng"
                value={text}
                onChange={(event) => setText(event.target.value)}
                rows={6}
                placeholder="Dán nội dung hợp đồng vào đây"
                className="w-full rounded-xl border border-line bg-ivory p-3 text-sm"
              />
              {tooShort && (
                <p className="mt-1 text-[13px] text-ink-2">Dán ít nhất 200 ký tự của hợp đồng.</p>
              )}
            </div>
          )}

          {consentRequired && !uploadLocked && (
            <label className="mt-3 flex items-start gap-2 text-[13px] text-ink-2">
              <input
                type="checkbox"
                checked={consent}
                onChange={(event) => setConsent(event.target.checked)}
                className="mt-1"
              />
              <span>{CONSENT_TEXT}</span>
            </label>
          )}

          <div className="mt-4">
            <p className="mb-2 text-[13px] text-ink-2">Bạn là bên nào? Không bắt buộc.</p>
            <RolePicker value={role} onChange={setRole} />
          </div>

          <div className="mt-4 flex items-center justify-between gap-3">
            <span className="text-xs text-ink-2">
              Chỉ mang tính tham khảo, không thay thế luật sư.
            </span>
            <button
              type="button"
              onClick={() => void submit()}
              disabled={!canSubmit}
              className="rounded-[10px] bg-primary px-5 py-2 font-medium text-white hover:bg-primary-hover disabled:cursor-not-allowed disabled:opacity-45"
            >
              Rà soát
            </button>
          </div>
        </div>

        <div className="mt-5 flex flex-wrap items-center justify-center gap-2 text-[13px] text-ink-2">
          <span>Chưa có hợp đồng? Thử ngay:</span>
          {samples.map((sample) => (
            <button
              key={sample.id}
              type="button"
              disabled={!ready || busy}
              onClick={() => void submitSample(sample.id)}
              className="rounded-[10px] border border-line bg-white px-3 py-1.5 text-ink hover:border-primary disabled:cursor-not-allowed disabled:opacity-45"
            >
              {sample.label}
            </button>
          ))}
        </div>
      </section>
    </main>
  )
}
