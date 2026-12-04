import { ROLE_LABELS, type RoleCode } from '../../lib/events'

/** Thứ tự hiển thị; "Để agent đoán" ở cuối như mockup. */
const ROLE_ORDER: RoleCode[] = [
  'ben_ban',
  'ben_mua',
  'ben_cung_cap_dich_vu',
  'ben_su_dung_dich_vu',
  'nguoi_lao_dong',
  'nguoi_su_dung_lao_dong',
  'ben_thue',
  'ben_cho_thue',
  'auto',
]

type Props = {
  value: RoleCode
  onChange(v: RoleCode): void
}

/** Nhóm chip chọn vai trò. Dùng ở màn Rà soát mới và hộp đổi vai trò. */
export function RolePicker({ value, onChange }: Props) {
  return (
    <div role="group" aria-label="Vai trò của bạn" className="flex flex-wrap gap-1.5">
      {ROLE_ORDER.map((code) => {
        const selected = code === value
        return (
          <button
            key={code}
            type="button"
            aria-pressed={selected}
            onClick={() => onChange(code)}
            className={
              selected
                ? 'rounded-full bg-ink px-3 py-1 text-[13px] text-white'
                : 'rounded-full bg-oat px-3 py-1 text-[13px] text-ink hover:bg-oat-2'
            }
          >
            {ROLE_LABELS[code]}
          </button>
        )
      })}
    </div>
  )
}
