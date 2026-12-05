/**
 * Kiểm tra file trước khi tạo session (spec frontend Task 7).
 * Chỉ nhận .pdf/.docx và tôn trọng giới hạn `AppConfig.upload_max_bytes`.
 */
const ALLOWED_EXTENSIONS = ['.pdf', '.docx'] as const

function megabytesLabel(bytes: number): string {
  const value = bytes / (1024 * 1024)
  return Number.isInteger(value) ? String(value) : value.toFixed(1).replace(/\.0$/, '')
}

/** Trả `null` khi hợp lệ, ngược lại trả câu thông báo hiển thị cho người dùng. */
export function validateFile(file: File, maxBytes: number): string | null {
  const name = file.name.toLowerCase()
  if (!ALLOWED_EXTENSIONS.some((ext) => name.endsWith(ext))) {
    return 'Chỉ nhận file .pdf hoặc .docx.'
  }
  if (file.size > maxBytes) {
    return `File lớn hơn ${megabytesLabel(maxBytes)} MB. Hãy tách hoặc nén file rồi thử lại.`
  }
  return null
}
