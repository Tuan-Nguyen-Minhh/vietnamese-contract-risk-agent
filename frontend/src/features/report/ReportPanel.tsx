/**
 * Panel báo cáo bên phải (Task 9).
 *
 * - Tiêu đề, loại hợp đồng, ngày ký, vai trò người dùng, nhãn phiên bản.
 * - Ba tab: Sai luật, Bất lợi, Giả định; số đếm; thông báo tab rỗng.
 * - Dải "báo cáo chưa hoàn tất", chân panel miễn trừ trách nhiệm.
 * - Đổi vai trò (Dialog) và sửa giả định → `startRun(kind: "rerun")`.
 * - Xem lại phiên bản cũ: ẩn nút sửa và nút đổi vai trò.
 *
 * Không ghi log nội dung hợp đồng (CLAUDE.md mục 7).
 */
import { useState } from 'react'
import type { RoleCode } from '../../lib/events'
import { ROLE_LABELS } from '../../lib/events'
import { currentReport, useRunStore } from '../chat/run-store'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '../../components/ui/select'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '../../components/ui/tabs'
import { Button } from '../../components/ui/button'
import { AssumptionCard } from './AssumptionCard'
import { FindingCard } from './FindingCard'
import { RoleDialog } from './RoleDialog'

type Props = {
  sessionId: string
}

type ReportTab = 'illegal' | 'unfavorable' | 'assumptions'

export function ReportPanel({ sessionId }: Props) {
  const runs = useRunStore((s) => s.runs)
  const startRun = useRunStore((s) => s.startRun)

  const [viewVersion, setViewVersion] = useState<{ sessionId: string; version?: number }>({
    sessionId,
  })
  const [viewTab, setViewTab] = useState<{ sessionId: string; tab: ReportTab }>({
    sessionId,
    tab: 'illegal',
  })
  const [roleDialogOpen, setRoleDialogOpen] = useState(false)

  // Trạng thái xem gắn với session: chuyển session thì tự quay lại bản mới nhất.
  const version = viewVersion.sessionId === sessionId ? viewVersion.version : undefined
  const tab = viewTab.sessionId === sessionId ? viewTab.tab : 'illegal'

  function selectVersion(next: number) {
    setViewVersion({ sessionId, version: next })
  }

  function selectTab(next: ReportTab) {
    setViewTab({ sessionId, tab: next })
  }

  const report = currentReport(runs, version)
  const latestVersion = currentReport(runs).version
  const isLatest = report.version === latestVersion
  const running = runs.at(-1)?.status === 'running'

  const illegal = report.findings.filter((f) => f.category === 'illegal')
  const unfavorable = report.findings.filter((f) => f.category === 'unfavorable')
  const assumptions = report.assumptions

  const completedVersions = Array.from(
    new Set(
      runs
        .filter((r) => r.kind !== 'followup' && r.version !== undefined)
        .map((r) => r.version as number),
    ),
  )
  const selectorVersions = Array.from(new Set([...completedVersions, report.version])).sort(
    (a, b) => a - b,
  )

  function confirmRole(role: RoleCode) {
    void startRun(sessionId, { kind: 'rerun', role })
  }

  function saveAssumption(assumptionId: string, value: string) {
    void startRun(sessionId, {
      kind: 'rerun',
      edits: [{ assumption_id: assumptionId, value }],
    })
  }

  const metadata = report.metadata
  const emptyText = running ? 'Agent đang tìm…' : 'Không có mục nào trong phần này.'

  return (
    <div className="flex h-full w-[44%] max-w-[560px] flex-none flex-col border-l border-line bg-white">
      <header aria-label="Thông tin báo cáo" className="px-5 pt-4 pb-2">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="font-serif text-[17px] leading-snug text-ink">
              {metadata?.title ?? 'Báo cáo rà soát'}
            </h2>
            {metadata !== undefined && (
              <>
                <p className="mt-1 text-[13px] text-ink-2">{metadata.contract_type_label}</p>
                <p className="text-[13px] text-ink-2">{`Ký ngày ${formatDate(metadata.signed_date)}`}</p>
                <p className="mt-1 text-[13px] text-ink">
                  Bạn là{' '}
                  <strong className="font-semibold">{ROLE_LABELS[metadata.user_party]}</strong>
                  {metadata.user_party_guessed ? ' (agent đoán)' : ''}
                </p>
              </>
            )}
          </div>

          <div className="flex flex-col items-end gap-1.5">
            {runs.length > 0 &&
              (selectorVersions.length >= 2 ? (
                <Select value={String(report.version)} onValueChange={(v) => selectVersion(Number(v))}>
                  <SelectTrigger
                    size="sm"
                    aria-label="Phiên bản báo cáo"
                    className="border-line bg-oat text-[12px] text-ink"
                  >
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {selectorVersions.map((v) => (
                      <SelectItem key={v} value={String(v)}>
                        Bản {v}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              ) : (
                <span className="text-[12px] text-ink-2">Bản {report.version}</span>
              ))}

            {isLatest && metadata !== undefined && (
              <Button
                type="button"
                size="xs"
                variant="outline"
                onClick={() => setRoleDialogOpen(true)}
                className="border-line bg-white text-ink"
              >
                Đổi
              </Button>
            )}
          </div>
        </div>
      </header>

      {report.incomplete && (
        <div className="mx-4 mt-2 rounded-lg bg-oat px-3 py-2 text-[13px] text-ink">
          Báo cáo chưa hoàn tất do lượt rà soát bị gián đoạn.
        </div>
      )}

      <Tabs
        value={tab}
        onValueChange={(v) => selectTab(v as ReportTab)}
        className="mt-1 flex min-h-0 flex-1 flex-col gap-0"
      >
        <TabsList
          variant="line"
          className="w-full justify-start gap-1 border-b border-line px-4 pb-0"
        >
          <TabsTrigger value="illegal" className="px-2 text-[13px]">
            Sai luật
            <CountBadge count={illegal.length} tone="illegal" />
          </TabsTrigger>
          <TabsTrigger value="unfavorable" className="px-2 text-[13px]">
            Bất lợi
            <CountBadge count={unfavorable.length} tone="unfavorable" />
          </TabsTrigger>
          <TabsTrigger value="assumptions" className="px-2 text-[13px]">
            Giả định
            <CountBadge count={assumptions.length} tone="assumptions" />
          </TabsTrigger>
        </TabsList>

        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3">
          <TabsContent value="illegal" className="mt-0 flex flex-col gap-2.5">
            {illegal.length === 0 ? (
              <p className="py-6 text-center text-[13px] text-ink-2">{emptyText}</p>
            ) : (
              illegal.map((finding) => (
                <FindingCard
                  key={finding.id}
                  finding={finding}
                  signedDate={metadata?.signed_date}
                />
              ))
            )}
          </TabsContent>

          <TabsContent value="unfavorable" className="mt-0 flex flex-col gap-2.5">
            {unfavorable.length === 0 ? (
              <p className="py-6 text-center text-[13px] text-ink-2">{emptyText}</p>
            ) : (
              unfavorable.map((finding) => (
                <FindingCard
                  key={finding.id}
                  finding={finding}
                  signedDate={metadata?.signed_date}
                />
              ))
            )}
          </TabsContent>

          <TabsContent value="assumptions" className="mt-0 flex flex-col gap-2.5">
            {assumptions.length === 0 ? (
              <p className="py-6 text-center text-[13px] text-ink-2">{emptyText}</p>
            ) : (
              assumptions.map((assumption) => (
                <AssumptionCard
                  key={assumption.id}
                  assumption={assumption}
                  canEdit={isLatest}
                  onSave={(value) => saveAssumption(assumption.id, value)}
                />
              ))
            )}
          </TabsContent>
        </div>
      </Tabs>

      <footer className="border-t border-line px-5 py-3 text-[12px] leading-relaxed text-ink-2">
        Mọi trích dẫn luật đã được đối chiếu nguyên văn. Báo cáo chỉ mang tính tham khảo, không thay
        thế tư vấn của luật sư.
      </footer>

      {metadata !== undefined && (
        <RoleDialog
          open={roleDialogOpen}
          onOpenChange={setRoleDialogOpen}
          role={metadata.user_party}
          onConfirm={confirmRole}
        />
      )}
    </div>
  )
}

function CountBadge({ count, tone }: { count: number; tone: 'illegal' | 'unfavorable' | 'assumptions' }) {
  const toneClass =
    tone === 'illegal'
      ? 'bg-rose text-rose-ink'
      : tone === 'unfavorable'
        ? 'bg-apricot text-apricot-ink'
        : 'bg-sky text-sky-ink'

  return (
    <span className={`rounded-full px-1.5 py-0.5 text-[11px] font-medium ${toneClass}`}>
      {count}
    </span>
  )
}

/** Trường `signed_date` dạng ISO (YYYY-MM-DD) → DD/MM/YYYY. */
function formatDate(iso: string): string {
  const [year, month, day] = iso.split('-')
  if (year !== undefined && month !== undefined && day !== undefined) {
    return `${day}/${month}/${year}`
  }
  return iso
}
