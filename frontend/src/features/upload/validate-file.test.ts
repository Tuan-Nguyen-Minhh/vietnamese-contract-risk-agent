/**
 * Task 7 — kiểm tra file upload (TDD: test trước).
 */
import { describe, expect, it } from 'vitest'
import { validateFile } from './validate-file'

const MB = 1024 * 1024

/** File trong jsdom không cho đặt `size` qua constructor, nên ghi đè thuộc tính. */
function fileOf(name: string, size: number): File {
  const file = new File(['x'], name)
  Object.defineProperty(file, 'size', { value: size })
  return file
}

describe('validateFile', () => {
  it('.pdf trong giới hạn thì hợp lệ', () => {
    expect(validateFile(fileOf('HD-mua-ban.pdf', MB), 2 * MB)).toBeNull()
  })

  it('.docx trong giới hạn thì hợp lệ', () => {
    expect(validateFile(fileOf('HD-lao-dong.docx', MB), 2 * MB)).toBeNull()
  })

  it('.png bị từ chối dù nhỏ', () => {
    expect(validateFile(fileOf('hinh.png', 1024), 2 * MB)).toBe('Chỉ nhận file .pdf hoặc .docx.')
  })

  it('file quá lớn hiện đúng số MB từ cấu hình', () => {
    expect(validateFile(fileOf('HD.docx', 3 * MB), 2 * MB)).toBe(
      'File lớn hơn 2 MB. Hãy tách hoặc nén file rồi thử lại.',
    )
  })

  it('không phân biệt hoa thường phần mở rộng', () => {
    expect(validateFile(fileOf('HD.PDF', 1024), 2 * MB)).toBeNull()
  })
})
