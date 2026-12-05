/**
 * Nhãn tiếng Việt cho từng tool của agent (README §5.2), hiện trong khối tiến trình
 * thay cho tên tool. Tool chưa có trong bảng hiện nhãn chung, không lộ tên kỹ thuật.
 * Thêm tool mới ở backend thì thêm nhãn vào đây.
 */
const TOOL_LABELS: Record<string, string> = {
  read_contract: 'Đọc file',
  segment_clauses: 'Tách điều khoản',
  extract_metadata: 'Xác định loại hợp đồng',
  search_law: 'Tra cứu luật',
  get_article: 'Đọc điều luật',
  run_rules: 'Kiểm tra theo quy tắc',
  get_checklist: 'Lấy danh mục cần kiểm',
  write_report: 'Viết báo cáo',
}

export const FALLBACK_TOOL_LABEL = 'Gọi công cụ'

export function toolLabel(tool: string): string {
  return TOOL_LABELS[tool] ?? FALLBACK_TOOL_LABEL
}
