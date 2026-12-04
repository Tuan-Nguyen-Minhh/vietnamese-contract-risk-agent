import type { LawArticle } from '../lib/events'

/**
 * Nguyên văn điều luật cho popover của mock.
 * Nội dung lấy đúng từ `docs/design/mockup.html` (`LAW`), không thêm điều mới.
 */
type LawKey = `${string}/${string}`

const ARTICLES: Record<LawKey, LawArticle> = {
  '36/2005/QH11/301': {
    law_label: 'Đ.301 Luật Thương mại 2005',
    article: '301',
    effective_text: 'Hiệu lực đến 31/12/2027',
    text: 'Mức phạt đối với vi phạm nghĩa vụ hợp đồng hoặc tổng mức phạt đối với nhiều vi phạm do các bên thoả thuận trong hợp đồng, nhưng không quá 8% giá trị phần nghĩa vụ hợp đồng bị vi phạm.',
  },
  '91/2015/QH13/141–142': {
    law_label: 'Đ.141, Đ.142 Bộ luật Dân sự 2015',
    article: '141–142',
    effective_text: 'Còn hiệu lực',
    text: 'Giao dịch dân sự do người không có quyền đại diện xác lập, thực hiện không làm phát sinh quyền, nghĩa vụ đối với người được đại diện, trừ trường hợp người được đại diện đã công nhận giao dịch…',
  },
}

export function getArticle(law: string, article: string): LawArticle | null {
  return ARTICLES[`${law}/${article}`] ?? null
}
