/**
 * Sidebar session: danh sách theo nhóm thời gian, đổi tên, xóa (spec frontend 5.3).
 * Chỉ mount phần dùng TanStack Query khi máy chủ đã sẵn sàng (`ready`).
 */
import { useState, type KeyboardEvent } from 'react'
import { useNavigate, useParams } from 'react-router'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '../../components/ui/alert-dialog'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '../../components/ui/dropdown-menu'
import type { SessionSummary } from '../../lib/events'
import { groupSessions } from './group-sessions'
import { useDeleteSession, useRenameSession, useSessions } from './useSessions'

function SessionRow({ session, active }: { session: SessionSummary; active: boolean }) {
  const navigate = useNavigate()
  const { sessionId } = useParams()
  const isCurrent = sessionId === session.id
  const rename = useRenameSession()
  const remove = useDeleteSession()
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(session.title)
  const [confirming, setConfirming] = useState(false)

  function startRename() {
    setDraft(session.title)
    setEditing(true)
  }

  function commitRename() {
    const title = draft.trim()
    setEditing(false)
    if (title !== '' && title !== session.title) {
      rename.mutate({ id: session.id, title })
    }
  }

  function onInputKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'Enter') {
      event.preventDefault()
      commitRename()
    } else if (event.key === 'Escape') {
      event.preventDefault()
      setEditing(false)
    }
  }

  const needsAttention = session.status === 'interrupted' || session.status === 'incomplete'

  return (
    <div
      data-testid="session-row"
      data-session-id={session.id}
      className="group/sess flex items-center gap-1"
    >
      {editing ? (
        <input
          aria-label="Tên phiên rà soát"
          autoFocus
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={onInputKeyDown}
          className="min-w-0 flex-1 rounded-[10px] border border-line bg-white px-3 py-1.5 text-[14px] outline-none"
        />
      ) : (
        <button
          type="button"
          onClick={() => navigate(`/s/${session.id}`)}
          className={`flex min-w-0 flex-1 items-center gap-1.5 rounded-[10px] px-3 py-2 text-left text-[14px] hover:bg-oat-2 ${
            active ? 'bg-oat-2 font-medium' : ''
          }`}
        >
          <span className="min-w-0 flex-1 truncate" title={session.title}>
            {session.title}
          </span>
          {needsAttention && (
            <span className="shrink-0 rounded-full bg-oat-2 px-2 py-0.5 text-[11px] text-ink-2">
              chưa hoàn tất
            </span>
          )}
          {session.counts.illegal > 0 && (
            <span
              title="Sai luật"
              className="shrink-0 rounded-full bg-rose px-1.5 py-0.5 text-[11px] font-medium text-rose-ink"
            >
              {session.counts.illegal}
            </span>
          )}
          {session.counts.unfavorable > 0 && (
            <span
              title="Bất lợi"
              className="shrink-0 rounded-full bg-apricot px-1.5 py-0.5 text-[11px] font-medium text-apricot-ink"
            >
              {session.counts.unfavorable}
            </span>
          )}
        </button>
      )}

      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <button
            type="button"
            aria-label={`Tùy chọn cho ${session.title}`}
            className="shrink-0 rounded-lg px-1.5 py-1 text-[13px] text-ink-2 hover:bg-oat-2"
          >
            ⋯
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem onSelect={startRename}>Đổi tên</DropdownMenuItem>
          <DropdownMenuItem variant="destructive" onSelect={() => setConfirming(true)}>
            Xóa
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>

      <AlertDialog open={confirming} onOpenChange={setConfirming}>
        <AlertDialogContent aria-describedby={undefined}>
          <AlertDialogHeader>
            <AlertDialogTitle>
              Xóa rà soát này? Hợp đồng và báo cáo sẽ bị xóa vĩnh viễn.
            </AlertDialogTitle>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Hủy</AlertDialogCancel>
            <AlertDialogAction
              onClick={() =>
                remove.mutate(session.id, {
                  onSuccess: () => {
                    if (isCurrent) navigate('/')
                  },
                })
              }
            >
              Xóa
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}

function SessionList() {
  const { data: sessions = [] } = useSessions()
  const { sessionId } = useParams()
  const groups = groupSessions(sessions, new Date())

  return (
    <nav aria-label="Danh sách rà soát" className="min-h-0 flex-1 overflow-y-auto">
      {groups.map((group) => (
        <div key={group.label}>
          <div className="px-3 pt-4 pb-1 text-[13px] text-ink-2">{group.label}</div>
          {group.items.map((item) => (
            <SessionRow key={item.id} session={item} active={item.id === sessionId} />
          ))}
        </div>
      ))}
    </nav>
  )
}

export default function Sidebar({ ready = true }: { ready?: boolean }) {
  const navigate = useNavigate()

  return (
    <aside className="flex w-[264px] shrink-0 flex-col bg-oat px-2.5 py-3.5">
      <div className="px-2.5 pb-3.5 font-serif text-[18px]">Rà soát hợp đồng</div>
      <button
        type="button"
        onClick={() => navigate('/')}
        className="flex w-full items-center gap-2 rounded-[10px] px-3 py-2 text-left text-[15px] font-medium hover:bg-oat-2"
      >
        <span
          aria-hidden="true"
          className="grid size-[22px] place-items-center rounded-full bg-primary text-[15px] leading-none text-white"
        >
          +
        </span>
        Rà soát mới
      </button>
      {ready && <SessionList />}
      <div className="mt-auto px-2.5 py-2.5 text-[13px] leading-relaxed text-ink-2">
        Không cần đăng nhập. Hợp đồng và báo cáo tự xóa sau 7 ngày.
      </div>
    </aside>
  )
}
