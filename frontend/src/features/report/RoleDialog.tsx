/**
 * Hộp đổi vai trò của người dùng. Chọn vai trò rồi "Rà soát lại" → panel gọi
 * `startRun(..., { kind: "rerun", role })`.
 */
import { useState } from 'react'
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '../../components/ui/dialog'
import { Button } from '../../components/ui/button'
import { RolePicker } from '../upload/RolePicker'
import type { RoleCode } from '../../lib/events'

type Props = {
  open: boolean
  onOpenChange(open: boolean): void
  /** vai trò hiện tại của người dùng (metadata.user_party) */
  role: RoleCode
  onConfirm(role: RoleCode): void
}

export function RoleDialog({ open, onOpenChange, role, onConfirm }: Props) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        {/* Chỉ mount khi mở để `selected` khởi tạo lại đúng vai trò hiện tại. */}
        {open && (
          <RoleDialogBody
            role={role}
            onCancel={() => onOpenChange(false)}
            onConfirm={(next) => {
              onOpenChange(false)
              if (next !== role) onConfirm(next)
            }}
          />
        )}
      </DialogContent>
    </Dialog>
  )
}

type BodyProps = {
  role: RoleCode
  onCancel(): void
  onConfirm(role: RoleCode): void
}

function RoleDialogBody({ role, onCancel, onConfirm }: BodyProps) {
  const [selected, setSelected] = useState<RoleCode>(role)

  return (
    <>
      <DialogHeader>
        <DialogTitle className="font-serif">Đổi vai trò của bạn</DialogTitle>
      </DialogHeader>

      <p className="text-[13px] text-ink-2">
        Báo cáo sẽ được rà soát lại theo vai trò bạn chọn; kết quả thành một phiên bản mới.
      </p>
      <RolePicker value={selected} onChange={setSelected} />

      <DialogFooter>
        <Button type="button" variant="outline" onClick={onCancel}>
          Huỷ
        </Button>
        <Button type="button" onClick={() => onConfirm(selected)}>
          Rà soát lại
        </Button>
      </DialogFooter>
    </>
  )
}
