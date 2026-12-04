/**
 * Một giả định của agent trong tab "Giả định". Bấm "Sửa giả định này" mở ô sửa;
 * lưu thì panel gọi `startRun(..., { kind: "rerun", edits: [...] })`.
 */
import { useState } from 'react'
import { Button } from '../../components/ui/button'
import type { Assumption } from '../../lib/events'

type Props = {
  assumption: Assumption
  canEdit: boolean
  onSave(value: string): void
}

export function AssumptionCard({ assumption, canEdit, onSave }: Props) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(assumption.text)

  function startEdit() {
    setDraft(assumption.text)
    setEditing(true)
  }

  function save() {
    const value = draft.trim()
    if (value === '') return
    setEditing(false)
    onSave(value)
  }

  return (
    <article className="rounded-xl bg-sky px-3.5 py-2.5 text-[13px] text-sky-ink">
      {editing ? (
        <div className="flex flex-col gap-2">
          <textarea
            aria-label="Nội dung giả định"
            value={draft}
            rows={3}
            onChange={(e) => setDraft(e.target.value)}
            className="w-full rounded-lg border border-sky-ink/20 bg-white px-2.5 py-1.5 text-[13px] text-ink outline-none focus-visible:border-sky-ink"
          />
          <div className="flex gap-2">
            <Button type="button" size="sm" onClick={save}>
              Lưu
            </Button>
            <Button type="button" size="sm" variant="outline" onClick={() => setEditing(false)}>
              Huỷ
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex items-start justify-between gap-3">
          <p className="leading-relaxed">{assumption.text}</p>
          {canEdit && assumption.editable && (
            <Button
              type="button"
              size="xs"
              variant="outline"
              onClick={startEdit}
              className="shrink-0 border-sky-ink/25 bg-white/70 text-sky-ink hover:bg-white"
            >
              Sửa giả định này
            </Button>
          )}
        </div>
      )}
    </article>
  )
}
