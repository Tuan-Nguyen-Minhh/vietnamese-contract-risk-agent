# Thiết kế kho luật và retrieval

Ngày: 2026-12-04
Trạng thái: đã duyệt (2026-12-04), bản sửa bỏ chia đợt, nạp đủ văn bản README §4. Bản trước (chỉ ba luật) đã duyệt cùng ngày. Các mục ở mục 16 vẫn mở.

Spec này chốt H5 (`CLAUDE.md` mục 5.1): đưa văn bản luật vào `laws/`, tách theo điều và khoản, gắn khoảng hiệu lực, đồng bộ vào Postgres (pgvector trên Neon), và cài `LawStore` mà agent và backend đã dùng. Mã H1–H13 theo bảng ở `CLAUDE.md` mục 5.1.

Ngoài phạm vi:

- Vòng lặp agent, tool `search_law`, `get_article`, nhật ký `provenance`, `args_summary`: [spec agent](2026-12-03-agent-design.md) mục 7, 9. Spec này chỉ cài phần bên trong `LawStore` (agent mục 9.3).
- Endpoint `/api/laws/article`: [spec backend](2026-12-04-backend-design.md) mục 7. Endpoint gọi `LawStore.get`.
- Quy tắc và checklist (H6), eval toàn agent (H11): spec riêng. Spec này chỉ chốt bộ câu hỏi đo retrieval (mục 11), spec Eval dùng lại.

Các chỗ ghi **(Claude đề xuất)** là quyết định của Claude khi viết spec, chưa được người dùng duyệt riêng. Danh sách ở mục 15. Các chỗ ghi **(cần kiểm)** phải đối chiếu nguồn chính thức trước khi dùng.

## 1. Mục đích

Agent chỉ được gọi một điều khoản là Sai luật khi điều luật làm căn cứ được lấy qua `get_article` và còn hiệu lực tại ngày ký (`CLAUDE.md` mục 7). Kho luật là nền của quy tắc đó: nếu nguyên văn sai hoặc ngày hiệu lực sai, mọi lớp kiểm chứng phía sau đều kiểm trên dữ liệu sai.

Với người xem CV, đây là phần RAG của dự án: pipeline nạp dữ liệu có kiểm tra, tìm kiếm kết hợp embedding và từ khóa, lọc theo thời gian, và có số đo recall@k so sánh từng cách tìm.

## 2. Mục tiêu, không làm, phản mục tiêu

**Mục tiêu**

- Nạp ngay từ đầu toàn văn **mọi luật và nghị định trong README §4** (danh sách ở mục 2.1) từ nguồn chính thức (README §7). Không chia đợt (người dùng chốt 2026-12-04).
- Nguyên văn trong `laws/` khớp nguồn; quá trình nạp lặp lại được và có kiểm tra tự động.
- Hiệu lực tính theo **từng điều**. Mặc định mọi điều theo hiệu lực của cả văn bản; ngoại lệ (điều bị sửa, bị bãi bỏ) sinh nháp từ chú thích của văn bản hợp nhất, người dùng chỉ duyệt các ngoại lệ đó (mục 6.3).
- `search_law` kết hợp embedding và BM25, chỉ trả điều có hiệu lực tại `on_date`.
- Retrieval vẫn chạy khi API embedding lỗi hoặc hết quota.
- Có số đo recall@k cho ba chế độ: chỉ BM25, chỉ embedding, kết hợp.

**Không làm (bản này)**

- Thông tư; văn bản không có trong README §4. Thêm sau theo cùng pipeline.
- Nguyên văn từ luật sửa đổi chưa xác nhận số hiệu (luật sửa đổi Luật Thương mại thông qua 13/11/2026, luật sửa đổi Bộ luật Lao động thông qua 21/11/2026; README §4): chưa nạp, giữ nguyên ghi chú "chưa xác nhận". Chỉ dùng **ngày** đã rõ trong README để cắt hiệu lực (mục 6.3).
- Luật sửa đổi đã có số hiệu (81/2025/QH15, 60/2024/QH15, 76/2025/QH15, 131/2025/QH15, 43/2024/QH15...) không nạp thành văn bản riêng: tác động của chúng vào kho qua văn bản hợp nhất và ngoại lệ hiệu lực (mục 6.3).
- Văn bản đã hết hiệu lực hoặc đã bị thay thế (Luật Xây dựng 50/2014/QH13, Nghị định 37/2015/NĐ-CP, Nghị định 13/2023/NĐ-CP, Luật Đầu tư 2020).
- Phụ lục và bảng kèm nghị định (ví dụ danh mục địa bàn theo vùng) **(Claude đề xuất)**: `parse.py` dừng ở tiêu đề "Phụ lục". Điều luật dẫn tới phụ lục vẫn trả nguyên văn của điều. Quy tắc cần số trong phụ lục thì lấy từ `params` theo spec quy tắc.
- Nguyên văn trước khi sửa đổi của các điều đã bị sửa, và luật cho hợp đồng ký trước ngày văn bản có hiệu lực. Với các ngày đó `get` trả `None` (mục 6.1).
- Reranker. Chỉ thêm khi recall@k cho thấy cần.
- Tự động cập nhật luật định kỳ, giao diện quản trị kho luật.
- OCR (thuộc `read_contract`, spec agent).

**Phản mục tiêu** (chạy được mà vẫn là thất bại)

- Một điều luật trong `laws/` có nguyên văn khác nguồn chính thức, hoặc được viết từ trí nhớ của model.
- `search_law` hoặc `get_article` trả một điều đã hết hiệu lực tại `on_date`.
- Nội dung hợp đồng (truy vấn của B3) xuất hiện trong log, trace, cache trên đĩa hay bảng luật trong Postgres.
- Máy chủ khởi động chậm vì phải nạp model hoặc embed lại kho.
- Cập nhật một điều luật mà phải embed lại cả kho hoặc deploy lại backend.

### 2.1. Danh sách văn bản

Lấy nguyên từ README §4 (tra cứu 03/12/2026). Cột "Thứ tự" là thứ tự nạp (mục 7.1). Số hiệu, ngày và tình trạng sửa đổi chỉ lấy từ README §4; mọi ngày hiệu lực chưa ghi ở đây là **(cần kiểm)** khi nạp, người dùng duyệt.

| Thứ tự | Văn bản | Số hiệu | Loại | Sửa đổi và hiệu lực đã biết (README §4) |
|---|---|---|---|---|
| 1 | Bộ luật Dân sự 2015 | 91/2015/QH13 | luật | Chưa thấy sửa đổi |
| 1 | Luật Thương mại 2005 | 36/2005/QH11 | luật | Hiệu lực 01/01/2006 (README §5.4). Luật sửa đổi thông qua 13/11/2026, số hiệu chưa xác nhận: hiệu lực chung 01/7/2027; Chương VII (Đ.292–319) bãi bỏ từ 01/01/2028 |
| 1 | Bộ luật Lao động 2019 | 45/2019/QH14 | luật | Luật sửa đổi thông qua 21/11/2026, hiệu lực 01/3/2027, số hiệu chưa xác nhận |
| 2 | Nghị định 145/2020/NĐ-CP | 145/2020/NĐ-CP | nghị định | Hướng dẫn Bộ luật Lao động |
| 2 | Nghị định 293/2025/NĐ-CP | 293/2025/NĐ-CP | nghị định | Lương tối thiểu vùng từ 01/01/2026 |
| 3 | Luật Trọng tài thương mại 2010 | 54/2010/QH12 | luật | Luật 81/2025/QH15 sửa một phần; dùng văn bản hợp nhất 60/VBHN-VPQH (2025) |
| 3 | Luật Giao dịch điện tử 2023 | 20/2023/QH15 | luật | Luật Dữ liệu 60/2024/QH15 sửa một phần |
| 4 | Luật Bảo vệ quyền lợi người tiêu dùng 2023 | 19/2023/QH15 | luật | Sẽ được sửa từ 01/7/2027 theo luật sửa đổi 4 luật (số hiệu chưa xác nhận) |
| 4 | Luật Nhà ở 2023 | 27/2023/QH15 | luật | Hiệu lực sớm từ 01/8/2024 theo Luật 43/2024/QH15 |
| 4 | Luật Kinh doanh bất động sản 2023 | 29/2023/QH15 | luật | Như trên |
| 4 | Luật Đất đai 2024 | 31/2024/QH15 | luật | Như trên; đã bị nhiều luật năm 2024–2025 sửa một phần (số hiệu chưa ghi trong README, lấy từ chú thích văn bản hợp nhất); Luật Đất đai (sửa đổi) mới trong chương trình Kỳ họp 2 khóa XVI, chưa thông qua |
| 5 | Luật Bảo vệ dữ liệu cá nhân 2025 | 91/2025/QH15 | luật | Hiệu lực 01/01/2026 |
| 5 | Nghị định 356/2025/NĐ-CP | 356/2025/NĐ-CP | nghị định | Hiệu lực 01/01/2026, thay Nghị định 13/2023/NĐ-CP |
| 6 | Luật Sở hữu trí tuệ 2005 | **số hiệu gốc cần kiểm** (README chỉ ghi luật sửa đổi 131/2025/QH15) | luật | Sửa đổi 2009, 2019, 2022 và 2025; bản sửa đổi 2025 hiệu lực 01/4/2026 |
| 6 | Luật Doanh nghiệp 2020 | 59/2020/QH14 | luật | Sửa đổi bởi 76/2025/QH15, hiệu lực 01/7/2025 |
| 6 | Luật Đầu tư 2025 | 143/2025/QH15 | luật | Hiệu lực 01/3/2026 |
| 6 | Luật Xây dựng 2025 | 135/2025/QH15 | luật | Hiệu lực 01/7/2026 |
| 6 | Nghị định 210/2026/NĐ-CP | 210/2026/NĐ-CP | nghị định | Thay Nghị định 37/2015/NĐ-CP về hợp đồng xây dựng |

- **Luật Sở hữu trí tuệ (người dùng chốt 2026-12-04):** vẫn nạp. Khi tải, số hiệu gốc đọc từ trang vbpl.vn, người dùng xác nhận (`number_confirmed`, mục 6.1). Chưa xác nhận thì `sync_db.py` không đồng bộ văn bản này.
- Quy mô ước lượng **(Claude đề xuất, số thật do `validate.py` đếm)**: khoảng 3.000–4.000 điều, 10.000–15.000 đoạn (mục 8.1). Dung lượng và quota kiểm ở mục 8.2, 8.5.

## 3. Ràng buộc

- Interface `LawStore`, `Article`, `ArticleHit` đã khóa (spec agent §9.3, plan agent Task 8). Chỉ được thêm trường, không đổi nghĩa.
- Máy chủ free có ngủ máy, RAM khoảng 512 MB, ổ đĩa container chỉ đọc file trong image (spec backend mục 3, 4).
- Postgres là Neon free đã dùng cho session (spec backend mục 10). Theo [Neon plans](https://neon.com/docs/introduction/plans) và [pricing](https://neon.com/pricing), tra ngày 2026-12-04: 1 GB dung lượng mỗi project (vượt thì bị chặn ghi), 100 CU-giờ mỗi project mỗi tháng, compute tự ngủ sau 5 phút rảnh. Bảng luật dùng chung database và chung Alembic với backend.
- Truy vấn do code gọi ở B3 là nguyên văn điều khoản hợp đồng (spec agent §7.3). Mọi nơi xử lý truy vấn tuân theo quy tắc dữ liệu người dùng (`CLAUDE.md` mục 7).
- Mọi lời gọi mô hình đi qua `src/llm/` (H1), dùng chung `UsageStore`, cờ `trains_on_data` và `TraceSink`.
- Chuẩn hóa NFC khi đọc; mở file với `encoding="utf-8"` (`CLAUDE.md` mục 8).

## 4. Cách tiếp cận đã cân nhắc

**Nạp luật**

| Cách | Đánh đổi |
|---|---|
| A. Crawl tự động hoàn toàn | Khoe pipeline tốt nhất; nhưng ngày hiệu lực từng điều không có sẵn trên trang, phải đoán |
| B. Soạn tay 50–100 điều cần dùng | Nhanh, chắc; kho quá nhỏ, retrieval không có gì để đo, ít thể hiện kỹ năng |
| **C. Lai (đã chọn)** | Script tải và tách toàn văn; ngày hiệu lực từng điều khai báo tay trong file riêng, người dùng duyệt vì đó là quyết định pháp lý |

**Phạm vi nạp**

| Cách | Đánh đổi |
|---|---|
| Chia đợt: ba luật trước, văn bản khác sau (bản trước) | Ít công duyệt lúc đầu; nhưng demo thiếu hẳn nhà ở, người tiêu dùng, dữ liệu cá nhân, xây dựng; retrieval đo trên kho nhỏ không giống lúc chạy thật |
| **Nạp đủ README §4 ngay (người dùng chốt 2026-12-04)** | Retrieval đo trên kho thật, có nhiễu giữa các văn bản; dung lượng Neon và quota embedding không phải rào cản (mục 8.2, 8.5). Công duyệt lớn hơn, giảm bằng cách duyệt hiệu lực theo ngoại lệ (bảng dưới) |

**Hiệu lực từng điều khi kho lớn**

| Cách | Đánh đổi |
|---|---|
| Override tay từng điều bị sửa | Chính xác; tốn công nhất với luật sửa nhiều lần (Đất đai, Sở hữu trí tuệ, Doanh nghiệp) |
| Ngày sàn cho cả văn bản: mọi điều hiệu lực từ ngày của lần sửa mới nhất | Không duyệt từng điều, luôn an toàn; hợp đồng ký trước ngày đó không tra được văn bản |
| **Mặc định theo cả văn bản + nháp ngoại lệ từ chú thích văn bản hợp nhất (người dùng chốt 2026-12-04)** | Người dùng chỉ duyệt danh sách điều bị sửa/bãi bỏ do script đề xuất; văn bản không đọc được chú thích thì dùng ngày sàn (mục 6.3) |

**Nơi lưu vector**

| Cách | Đánh đổi |
|---|---|
| File `.npy` trong image, nạp vào RAM | Nhanh nhất, test không cần DB; nhưng cập nhật luật phải build lại image và deploy lại |
| Vector database riêng (Qdrant, Pinecone...) | Thêm một dịch vụ free phải ngủ và đánh thức |
| **pgvector trên Neon (người dùng chọn)** | Dùng lại database đã có; cập nhật luật bằng một lệnh đồng bộ, không deploy lại; mỗi lần tìm thêm một vòng mạng tới Neon; BM25 vẫn chạy trong Python vì full-text search của Postgres không có BM25 và bộ tách từ tiếng Việt |

**Embedding câu truy vấn lúc chạy**

| Cách | Đánh đổi |
|---|---|
| Voyage | 200 triệu token free; chưa gắn thẻ chỉ 3 RPM, quá chật cho lúc chạy |
| Gemini | Free khoảng 100 RPM; gói free có thể dùng dữ liệu để cải thiện sản phẩm, nên `trains_on_data: true` |
| Model trong container (e5-small ONNX) | Dữ liệu không rời máy; tốn 250–300 MB RAM trên máy 512 MB, đánh thức chậm |
| Tự host trên dịch vụ free khác | Thêm một dịch vụ ngủ và đánh thức, khởi động lạnh chồng lên nhau |
| Chỉ BM25 | Đơn giản; trái nguyên tắc "kết hợp" đã chốt, người xem ít thấy kỹ năng RAG |
| **Cloudflare Workers AI `@cf/baai/bge-m3` (đã chọn)** | Free 10.000 neuron/ngày (khoảng 9 triệu token); vượt mức thì báo lỗi, không tính tiền; không train, không lưu đầu vào; `bge-m3` đa ngôn ngữ và là open weights |

Lý do chọn `bge-m3`: model mở, nên khi cần dữ liệu không rời máy chủ có thể tự chạy đúng model đó mà không phải embed lại kho. Không giữ provider embedding dự phòng thứ hai: mỗi model cần một bộ vector riêng của kho; lỗi thì hạ xuống BM25 (mục 9).

Thông tin Cloudflare tra ngày 2026-12-04:

- [Data usage](https://developers.cloudflare.com/workers-ai/platform/data-usage/): không dùng nội dung khách hàng để train; suy luận chuẩn không lưu đầu vào, đầu ra. Ngoại lệ: dùng R2, KV, Vectorize, AI Gateway logging/caching, chế độ async/batch. Spec này không dùng các tính năng đó.
- [Limits](https://developers.cloudflare.com/workers-ai/platform/limits/): text embeddings 3.000 request/phút. Trang không ghi giới hạn số văn bản mỗi request.
- [Pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/): 10.000 neuron/ngày miễn phí, reset 00:00 UTC; `bge-m3` 1.075 neuron mỗi triệu token đầu vào (kiểm lại ngày 2026-12-04, không đổi).
- [bge-m3](https://developers.cloudflare.com/workers-ai/models/bge-m3/): context 60.000 token; có endpoint tương thích OpenAI `/v1/embeddings`. Trang không ghi số chiều vector và số văn bản tối đa mỗi request: **(cần kiểm)** bằng một lời gọi thật khi viết adapter.

## 5. Cấu trúc thư mục

```
laws/
├── sources.yaml            # Danh sách văn bản: số hiệu, tên, URL nguồn, ngày tải (sửa tay)
├── raw/<slug>.html         # Bản tải về từ nguồn chính thức, không sửa
├── parsed/<slug>.yaml      # Sinh bởi parse.py, không sửa tay
├── effective/<slug>.yaml   # Hiệu lực từng điều, sửa tay, người dùng duyệt
└── review/<slug>.md        # Phiếu đối chiếu sinh bởi review_sheet.py
src/retrieval/
├── store.py                # InMemoryLawStore (đã có, dev và test)
├── hybrid.py               # HybridLawStore: xếp hạng, hạ chế độ, cập nhật nóng
├── repo.py                 # LawRepo: PgLawRepo (pgvector) + MemoryLawRepo (test)
├── models.py  corpus.py    # Mô hình dữ liệu; đọc parsed + effective, dựng phiên bản điều luật
├── parse_html.py  validate.py  review.py  sync.py   # Logic của các script nạp
├── chunking.py             # Tách điều thành đoạn theo khoản
├── tokenize.py             # Tách từ tiếng Việt cho BM25
├── bm25.py
├── fusion.py               # Reciprocal Rank Fusion, gộp về điều
├── eval.py                 # Chỉ số recall@k, MRR
└── tables.py               # Bảng SQLAlchemy của kho luật (mục 8.4)
src/llm/embeddings.py       # EmbeddingClient, adapter tương thích OpenAI
migrations/versions/        # Thêm migration: extension vector + bảng luật (Alembic của backend)
scripts/laws/
├── fetch.py  parse.py  validate.py  review_sheet.py  sync_db.py
evals/retrieval/queries.yaml   # Bộ câu hỏi đo recall@k (mục 11)
```

`<slug>` là số hiệu viết thường, bỏ dấu (`đ` thành `d`), `/` thay bằng `-`: `36-2005-qh11`, `145-2020-nd-cp` **(Claude đề xuất)**. Tên file chỉ có ký tự ASCII để tránh lỗi đường dẫn trên Windows; trường `law` vẫn giữ số hiệu có dấu (`145/2020/NĐ-CP`).

**Nguồn sự thật là YAML trong git**, nơi nguyên văn được duyệt và có lịch sử. Bảng luật trong Postgres là bản dẫn xuất, dựng lại được bất cứ lúc nào bằng `sync_db.py`. Không sửa tay dữ liệu luật trong DB. Backend không cần `laws/` trong image.

## 6. Mô hình dữ liệu

### 6.1. `laws/sources.yaml`

```yaml
- law: "36/2005/QH11"
  slug: 36-2005-qh11
  doc_type: luat                            # luat | nghi_dinh
  name: "Luật Thương mại"
  short_label: "Luật Thương mại 2005"     # dùng trong Article.label
  source_url: "https://vbpl.vn/..."        # trang toàn văn hoặc văn bản hợp nhất
  consolidated: null                        # số VBHN nếu dùng văn bản hợp nhất
  known_amendments: []                      # luật sửa đổi đã biết có số hiệu (README §4), validate đối chiếu
  fetched_at: 2026-12-05
  effective_from: 2006-01-01                # ngày hiệu lực của văn bản gốc
  number_confirmed: true                    # số hiệu đã đối chiếu nguồn chính thức
  expected_articles: null                   # người dùng điền sau khi xác nhận số điều
  reviewed_by: null                         # người dùng điền sau khi duyệt phiếu đối chiếu
```

- `effective_from` của 36/2005/QH11 lấy từ README §5.4 (quy tắc `TM-301-PENALTY-CAP`). Ngày hiệu lực của các văn bản khác **(cần kiểm)** khi nạp, trừ các ngày đã ghi ở mục 2.1.
- Dùng văn bản gốc hay văn bản hợp nhất cho từng văn bản **(cần kiểm)**: nếu văn bản đã bị sửa đổi một phần, chọn văn bản hợp nhất trên vbpl.vn và ghi số VBHN (đã biết: 60/VBHN-VPQH cho 54/2010/QH12). Người dùng duyệt lựa chọn này.
- `known_amendments` ghi luật sửa đổi có số hiệu trong README §4 (ví dụ `["76/2025/QH15"]` cho 59/2020/QH14, `["131/2025/QH15"]` cho Luật Sở hữu trí tuệ). Luật sửa đổi chưa xác nhận số hiệu không ghi vào đây; chúng được xử lý bằng override cắt hiệu lực (mục 6.3).
- **Cổng đồng bộ (Claude đề xuất):** `sync_db.py` chỉ đồng bộ văn bản có `number_confirmed: true` và `reviewed_by` khác rỗng. Văn bản đang chờ duyệt vẫn nằm trong `laws/`, vẫn qua `validate.py`, nhưng không vào Postgres. Kho chỉ được coi là xong khi mọi văn bản ở mục 2.1 đã qua cổng này.

**Phạm vi ngày được hỗ trợ (người dùng chốt 2026-12-04).** Mỗi luật hoặc nghị định chỉ nạp **một** văn bản hiện hành:

- Điều chưa từng bị sửa: hiệu lực từ `effective_from` của văn bản.
- Điều đã bị sửa theo văn bản hợp nhất: `effective_from` của điều đó là ngày luật sửa đổi có hiệu lực, ghi trong `effective/<slug>.yaml` (mục `overrides`, có `reason` và `source`). Hợp đồng ký trước ngày đó nhận `None` từ `get`.
- Hợp đồng ký trước `effective_from` của văn bản: mọi điều của văn bản đó trả `None`.
- Hợp đồng ký từ ngày luật sửa đổi chưa nạp có hiệu lực: mọi điều của văn bản bị sửa trả `None` (mục 6.3, cắt hiệu lực cả văn bản).

Kho có thể thiếu, nhưng không bao giờ đưa câu chữ không áp dụng tại `on_date`. `None` khiến finding Sai luật bị hạ xuống Bất lợi hoặc bị rút (spec agent §7.5). Parse luật sửa đổi để dựng phiên bản cũ là việc sau (`versions`, mục 6.3).

### 6.2. `laws/parsed/<slug>.yaml` (sinh tự động)

```yaml
law: "36/2005/QH11"
articles:
  - article: "301"                 # đã qua normalize_article
    title: "Mức phạt vi phạm"
    chapter: "VII"
    text: "<nguyên văn cả điều, NFC>"
    clauses:
      - clause: "1"
        text: "<nguyên văn khoản>"
```

- Điều không có khoản: `clauses` rỗng; cả điều là một đoạn.
- Số điều có chữ (`10a`) giữ nguyên, viết thường.
- `text` của điều là nối nguyên văn các khoản theo đúng định dạng nguồn; `get_article` trả `text` này.

### 6.3. `laws/effective/<slug>.yaml` (sửa tay)

**Mặc định theo cả văn bản (người dùng chốt 2026-12-04).** Mọi điều hiệu lực từ `effective_from` của văn bản, không có ngày hết. File này chỉ ghi các ngoại lệ:

```yaml
law: "36/2005/QH11"
overrides:
  - articles: "*"                  # cả văn bản
    effective_to: 2027-06-30
    reason: "Luật sửa đổi Luật Thương mại có hiệu lực chung từ 01/7/2027, chưa nạp (README §4)"
    source: "Luật sửa đổi Luật Thương mại thông qua 13/11/2026, số hiệu chưa xác nhận"
    origin: manual                 # manual | vbhn_footnote
    reviewed_by: null              # người dùng điền khi duyệt
  - articles: "292-319"            # một số, danh sách, khoảng, hoặc "*"
    effective_to: 2027-12-31
    reason: "Chương VII bị bãi bỏ từ 01/01/2028 (README §4)"
    source: "Luật sửa đổi Luật Thương mại thông qua 13/11/2026, số hiệu chưa xác nhận"
    origin: manual
    reviewed_by: null
versions: []                        # phiên bản thay nguyên văn do luật sửa đổi
```

- Mục `overrides` có thể đặt `effective_from` (điều đã bị sửa, mục 6.1), `effective_to`, hoặc cả hai.
- **Gộp nhiều override cho cùng một điều (Claude đề xuất):** `effective_from` lấy ngày **muộn nhất**, `effective_to` lấy ngày **sớm nhất**, không phụ thuộc thứ tự trong file. Ví dụ trên: Đ.301 hiệu lực đến hết 30/6/2027. Lý do: mỗi override chỉ thu hẹp khoảng hiệu lực, nên thêm một override không bao giờ làm một điều sống lâu hơn.
- `versions` dành cho điều bị luật sửa đổi thay nguyên văn: mỗi mục có `article`, `effective_from`, `effective_to`, `text`, `source` (số hiệu luật sửa đổi và URL). Nguyên văn lấy từ văn bản sửa đổi tải về `raw/`, không gõ tay. Bản đầu để trống (mục 6.1).
- Mục `overrides` nào cũng phải có `reason` và `source`; `validate.py` từ chối mục thiếu.

**Ngoại lệ sinh từ chú thích văn bản hợp nhất (người dùng chốt 2026-12-04).** Văn bản hợp nhất trên vbpl.vn ghi chú thích ở từng điều bị sửa đổi, bổ sung hoặc bãi bỏ, kèm số hiệu luật sửa đổi. `parse.py` đọc các chú thích đó và ghi nháp vào `effective/<slug>.yaml` với `origin: vbhn_footnote`, `reviewed_by: null`:

- Điều được sửa đổi, bổ sung: override `effective_from` = ngày luật sửa đổi có hiệu lực; `source` = số hiệu luật sửa đổi và điều khoản sửa, chép từ chú thích.
- Điều bị bãi bỏ: override `effective_to` = ngày trước ngày bãi bỏ có hiệu lực.
- Chú thích không có ngày hiệu lực: để trống ngày; `validate.py` báo `override_incomplete` cho tới khi người dùng điền từ nguồn chính thức.
- `parse.py` chạy lại không ghi đè mục `origin: manual` hay mục đã có `reviewed_by`; chỉ thay các mục nháp chưa duyệt.
- Định dạng chú thích trên vbpl.vn **(cần kiểm)** khi viết parser (mục 16).

Người dùng chỉ duyệt các mục override (phiếu đối chiếu liệt kê đủ, mục 7), không duyệt từng điều không có ngoại lệ.

**Ngày sàn khi không đọc được chú thích.** Văn bản đã bị sửa mà không có văn bản hợp nhất, hoặc chú thích không đọc được, thì dùng một override `articles: "*"` với `effective_from` = ngày hiệu lực của lần sửa mới nhất mà nguyên văn đã nạp phản ánh. Mọi câu chữ khi đó đều đúng cho hợp đồng ký từ ngày sàn; hợp đồng ký trước nhận `None`. Người dùng duyệt ngày sàn như mọi override.

**Đối chiếu luật sửa đổi đã biết.** Mỗi số hiệu trong `known_amendments` (mục 6.1) phải xuất hiện trong `source` của ít nhất một override của văn bản đó, hoặc văn bản có ngày sàn. Thiếu thì `validate.py` báo `amendment_unaccounted`: văn bản hợp nhất đã tải có thể chưa cập nhật lần sửa đó.

**Cắt hiệu lực theo luật sửa đổi chưa nạp (người dùng chốt 2026-12-04).** Ba văn bản đã có luật sửa đổi thông qua nhưng chưa xác nhận số hiệu, nên không biết điều nào bị sửa. Để không bao giờ trả câu chữ có thể đã bị thay, cắt hiệu lực **cả văn bản** ở ngày trước ngày luật sửa đổi có hiệu lực (ngày lấy từ README §4):

| Văn bản | Override `"*"` | Căn cứ ngày (README §4) |
|---|---|---|
| 36/2005/QH11 | `effective_to: 2027-06-30` | Luật sửa đổi 4 luật hiệu lực chung 01/7/2027 |
| 19/2023/QH15 | `effective_to: 2027-06-30` | Luật Bảo vệ quyền lợi người tiêu dùng được sửa từ 01/7/2027 |
| 45/2019/QH14 | `effective_to: 2027-02-28` | Luật sửa đổi Bộ luật Lao động hiệu lực 01/3/2027 |

- `source` ghi "số hiệu chưa xác nhận". Người dùng điền `reviewed_by` khi duyệt. Khi nạp được luật sửa đổi, thay override cắt bằng các ngoại lệ theo từng điều.
- Hợp đồng ký từ các ngày đó nhận `None` cho mọi điều của văn bản; finding Sai luật dựa trên văn bản đó bị hạ xuống Bất lợi hoặc bị rút (spec agent §7.5).
- **Override Chương VII giữ nguyên (người dùng chốt 2026-12-04).** Khoảng `292-319` và ngày `2027-12-31` lấy từ README §4. Theo quy tắc gộp ở trên, override cắt cả văn bản đến 30/6/2027 đang chặt hơn; override Chương VII vẫn giữ để còn đúng khi override cắt được thay bằng ngoại lệ theo từng điều.
- README §4 còn câu hỏi mở: trần 8% áp dụng theo ngày ký hay ngày vi phạm (điều khoản chuyển tiếp). Kho lọc theo ngày ký (`signed_date`), như mọi tra cứu; câu hỏi này để người dùng duyệt khi có luật sửa đổi.

### 6.4. Phiên bản điều luật trong bộ nhớ

`corpus.py` gộp `parsed` và `effective` thành danh sách `ArticleVersion(law, article, version_id, title, text, clauses, effective_from, effective_to | None)`. Một `(law, article)` có thể có nhiều phiên bản; các khoảng hiệu lực không chồng nhau. `effective_to` tính **cả ngày đó** (hiệu lực đến hết `2027-12-31`).

## 7. Pipeline nạp

Chạy tay trên máy dev, **theo từng văn bản**. Mỗi lệnh đọc đầu ra của lệnh trước.

| Bước | Lệnh | Làm gì | Ai |
|---|---|---|---|
| 1 | `fetch.py <slug>` | Tải `source_url` vào `raw/<slug>.html`. Một request mỗi giây, User-Agent chung, không gửi thông tin cá nhân. Trang chặn tải tự động thì người dùng tải tay vào `raw/` | Script |
| 2 | `parse.py <slug>` | Tách Chương / Mục / Điều / Khoản từ HTML, chuẩn hóa NFC, dừng ở "Phụ lục", ghi `parsed/<slug>.yaml`; đọc chú thích văn bản hợp nhất, ghi nháp override vào `effective/<slug>.yaml` (mục 6.3) | Script |
| 3 | `validate.py` | Kiểm toàn kho (danh sách dưới) | Script |
| 4 | `review_sheet.py <slug>` | Sinh `laws/review/<slug>.md`: số hiệu đọc được trên trang nguồn, số điều, **mọi** override (điều, ngày, `origin`, `reason`, `source`), `known_amendments` và override tương ứng, 10 điều ngẫu nhiên kèm link nguồn để đối chiếu bằng mắt | Script |
| 5 | Duyệt | Đối chiếu phiếu với nguồn; xác nhận số hiệu (`number_confirmed`), số điều (`expected_articles`); duyệt từng override (`reviewed_by` trong `effective/`); điền `reviewed_by` của văn bản trong `sources.yaml` | **Người dùng** |
| 6 | `sync_db.py` | Đồng bộ vào Postgres các văn bản đã qua cổng (mục 6.1): tách đoạn, tách từ, chỉ embed đoạn mới hoặc đổi chữ, xóa đoạn đã bỏ (mục 8.5) | Script, người dùng chạy |

`validate.py` thất bại khi:

- Số điều không liên tục (thiếu hoặc trùng số), trừ số có chữ.
- Có điều hoặc khoản rỗng; có ký tự thay thế `�`; văn bản chưa ở dạng NFC.
- Số điều khác `expected_articles` trong `sources.yaml` (người dùng điền sau khi xác nhận ở bước 5).
- Override trỏ tới điều không tồn tại, thiếu `reason`/`source`, thiếu ngày (`override_incomplete`), hoặc các phiên bản chồng khoảng hiệu lực.
- Một số hiệu trong `known_amendments` không có override hay ngày sàn tương ứng (`amendment_unaccounted`, mục 6.3).
- `slug` không khớp quy ước ở mục 5, hoặc hai văn bản trùng `law`/`slug`.
- `sync_db.py` chạy `validate.py` trước và dừng nếu có lỗi. Văn bản có `reviewed_by` trong `sources.yaml` mà còn override chưa duyệt cũng là lỗi.

### 7.1. Thứ tự nạp

Toàn bộ văn bản ở mục 2.1 thuộc phạm vi bản này; thứ tự chỉ là thứ tự làm **(Claude đề xuất)**:

1. Bộ luật Dân sự, Luật Thương mại, Bộ luật Lao động: quy tắc đợt 1 trích ba văn bản này (spec quy tắc mục 3); parser được hoàn thiện trên ba văn bản dài nhất trước.
2. Nghị định 145/2020/NĐ-CP, 293/2025/NĐ-CP: kiểm parser với định dạng nghị định, đi cùng hợp đồng lao động.
3. Luật Trọng tài thương mại, Luật Giao dịch điện tử: áp dụng cho mọi hợp đồng; văn bản hợp nhất đầu tiên để kiểm phần đọc chú thích.
4. Người tiêu dùng, nhà ở, kinh doanh bất động sản, đất đai.
5. Dữ liệu cá nhân (luật và Nghị định 356/2025/NĐ-CP).
6. Sở hữu trí tuệ, doanh nghiệp, đầu tư, xây dựng (luật và Nghị định 210/2026/NĐ-CP).

Mỗi văn bản đi hết bước 1–6 rồi mới sang văn bản sau, để lỗi parser lộ sớm. Bộ câu hỏi đo (mục 11) soạn sau khi mọi văn bản đã đồng bộ.

Kiểm nguyên văn: `parse.py` có test trên HTML mẫu tự soạn (văn bản giả ghi rõ là giả, đủ các kiểu đánh số, có dòng `Mục`, có chú thích kiểu văn bản hợp nhất, có phần "Phụ lục"); trên dữ liệu thật, đối chiếu bằng review sheet ở bước 4–5. Không có nguyên văn nào được viết tay hay sinh bằng LLM.

Cấu trúc HTML của vbpl.vn, cho cả luật, nghị định và văn bản hợp nhất, **(cần kiểm)** khi viết `parse.py`; parser viết riêng cho định dạng đó, có test bằng fixture cắt từ trang thật của từng loại.

Bản quyền: văn bản quy phạm pháp luật không thuộc đối tượng bảo hộ quyền tác giả theo Điều 15 Luật Sở hữu trí tuệ **(cần kiểm)**.

## 8. Index

### 8.1. Đoạn (chunk)

- Mỗi khoản của một phiên bản điều luật là một đoạn; điều không có khoản là một đoạn **(Claude đề xuất)**. Lý do: điều dài trong BLDS làm loãng vector; interface vẫn trả về điều.
- Văn bản đưa vào embedding: `"{short_label} Điều {article}. {title}\n{clause_text}"`, để đoạn mang ngữ cảnh văn bản và tên điều.
- Mỗi đoạn mang `version_id`, nên lọc theo ngày làm ở mức đoạn.

### 8.2. Dense

- `@cf/baai/bge-m3` qua `EmbeddingClient` (mục 9.1), `purpose="retrieval.index"` lúc build, `"retrieval.query"` lúc chạy.
- Vector chuẩn hóa L2, lưu ở cột `embedding` kiểu `vector(1024)` của pgvector. [Danh sách extension của Neon](https://neon.com/docs/extensions/pg-extensions) (tra ngày 2026-12-04) ghi pgvector 0.8.7, có `halfvec`; phiên bản trên database thật vẫn kiểm khi tạo extension (mục 16).
- Ước lượng dung lượng **(Claude đề xuất, số thật đo sau lần đồng bộ đầu bằng `pg_total_relation_size`)**: 10.000–15.000 đoạn × 4 KB vector ≈ 40–60 MB; cộng nguyên văn, `tokens`, index B-tree, toàn bộ bảng `law_*` dưới 200 MB, tức dưới 20% của 1 GB/project, phần còn lại cho dữ liệu session. Nếu đo thấy vượt 300 MB thì đổi sang `halfvec(1024)` (giảm nửa phần vector) bằng một migration và đồng bộ lại.
- Lúc chạy: một câu SQL lọc theo ngày rồi xếp theo khoảng cách cosine (`<=>`), lấy top 50:

```sql
SELECT c.id, c.law, c.article, c.version_id
FROM law_chunks c JOIN law_article_versions v ON v.version_id = c.version_id
WHERE v.effective_from <= :on_date
  AND (v.effective_to IS NULL OR :on_date <= v.effective_to)
  AND c.embedding_model = :model
ORDER BY c.embedding <=> :q
LIMIT 50;
```

- **Index ANN: đã thêm HNSW ngày 2026-12-16 (người dùng duyệt, thay quyết định "quét tuần tự" 2026-12-04).** Lý do: đo trên kho đầy đủ 9.398 đoạn (plan Task 12 Step 7), độ trễ nhánh dense vượt ngưỡng 50 ms rất xa (xem mục 16) dù số đoạn nhỏ hơn ước tính ban đầu. Migration `0003_law_hnsw` tạo `ix_law_chunks_embedding_hnsw` bằng `CREATE INDEX ... USING hnsw (embedding vector_cosine_ops)`. Code tìm kiếm vẫn một câu SQL, trước đó đặt theo phiên bằng một câu `SELECT set_config('hnsw.iterative_scan', 'strict_order', true), set_config('hnsw.ef_search', '60', true)` (pgvector 0.8.7 trên Neon; cập nhật 2026-12-20 từ `ef_search = 100` để giữ Index Scan và tiết kiệm 1 RTT, recall@10 bằng exact/100) để lọc ngày vẫn đủ `LIMIT 50` mà thứ tự khoảng cách vẫn đúng. Đo recall@k ba chế độ trước/sau HNSW trên cùng bộ câu (mục 11, `evals/results/`); nếu recall@10 tụt đáng kể thì tăng `ef_search` hoặc xét `halfvec`. `MemoryLawRepo` (bộ đo/unit test không cần DB) vẫn tìm chính xác trong bộ nhớ.
- Truy vấn gửi tới Postgres chỉ là vector, không có văn bản truy vấn.

### 8.3. BM25

- Chữ thường, giữ dấu, NFC, bỏ dấu câu.
- Ba cách tách từ được so bằng recall@k (mục 11), chọn một cho bản chạy thật **(Claude đề xuất)**: (a) âm tiết + bigram âm tiết, không cần thư viện; (b) `pyvi`; (c) `underthesea`. Ưu tiên (a) nếu chênh lệch nhỏ, vì không thêm phụ thuộc nặng vào image.
- Token của từng đoạn tính lúc đồng bộ, lưu ở cột `tokens text[]` của `law_chunks`. `law_index_meta.tokenizer` ghi dạng `tên@phiên bản` (ví dụ `syllable_bigram@1`); đổi hành vi một bộ tách từ thì tăng phiên bản trong `TOKENIZER_VERSIONS`. Đồng bộ tách lại token của đoạn được giữ khi chuỗi này đổi; `HybridLawStore` coi phiên bản lệch hoặc thiếu gói như bộ tách từ không dùng được: không dựng BM25, `search` chỉ chạy dense, `get` vẫn chạy.
- BM25 tự cài trong Python (k1 = 1,5, b = 0,75), không cần thư viện ngoài. Khi khởi động, `HybridLawStore` đọc `tokens` của mọi đoạn từ Postgres và dựng chỉ mục ngược trong RAM.
- **Chỉ mục gọn cho kho đầy đủ (Claude đề xuất).** 10.000–15.000 đoạn cho khoảng 1–2 triệu cặp (từ, đoạn). Lưu mỗi posting thành tuple Python sẽ tốn hàng trăm MB trên máy 512 MB. Vì vậy danh sách posting của mỗi từ lưu bằng `array` (id đoạn kiểu số nguyên, tần suất), không dùng dict hay tuple cho từng posting. Mục tiêu: chỉ mục dưới 64 MB, dựng dưới 3 giây; test đo kích thước trên kho giả cùng cỡ, Task nạp thật đo lại trên kho thật.
- Không dùng full-text search của Postgres: không có BM25, không có bộ tách từ tiếng Việt. Extension `pg_search` **không có** trên Neon ([danh sách extension](https://neon.com/docs/extensions/pg-extensions), tra ngày 2026-12-04).

### 8.4. Bảng Postgres

Thêm bằng một migration Alembic trong `migrations/` của backend (`CREATE EXTENSION IF NOT EXISTS vector` + các bảng) **(Claude đề xuất)**:

| Bảng | Cột chính |
|---|---|
| `law_documents` | `law` (khóa), `doc_type`, `name`, `short_label`, `effective_from`, `source_url`, `consolidated` |
| `law_article_versions` | `id`, `law`, `article`, `version_id` (chuỗi `law:article:effective_from`, **duy nhất**), `title`, `text`, `effective_from`, `effective_to` (null được); duy nhất `(law, article, effective_from)` |
| `law_chunks` | `id`, `version_id` (khóa ngoại tới `law_article_versions.version_id`, `ON DELETE CASCADE`), `law`, `article`, `clause`, `embed_text`, `content_hash` (duy nhất), `tokens text[]`, `embedding vector(1024)`, `embedding_model` |
| `law_index_meta` | Một dòng: `corpus_hash` (SHA-256 của `parsed/` + `effective/`), `embedding_model`, `dim`, `tokenizer`, `chunk_count`, `synced_at` |

- Index B-tree: `law_article_versions (law, article, effective_from)` cho `get`; `law_chunks (version_id)` cho phép nối; `law_chunks (content_hash)` duy nhất cho đồng bộ. Index HNSW `ix_law_chunks_embedding_hnsw` trên `law_chunks.embedding` (migration 0003, mục 8.2).
- Job dọn dữ liệu 7 ngày của backend (spec backend mục 11) **không** đụng tới các bảng `law_*`. Test kiểm điều này.
- `content_hash` = SHA-256 của `embedding_model` + `version_id` + khoản + `embed_text`, nên duy nhất theo từng phiên bản và khoản (hai khoản cùng nguyên văn, hoặc cùng một khoản không đổi ở hai phiên bản, không trùng hash). Đổi model thì mọi hash đổi, nên đồng bộ lại sẽ embed lại toàn bộ; đổi `effective_from` của một phiên bản (đổi `version_id`) thì các đoạn của nó cũng embed lại.

### 8.5. Đồng bộ (`sync_db.py`)

1. Chạy `validate.py`. Chỉ lỗi có `law` thuộc văn bản đã qua cổng (mục 6.1) làm dừng đồng bộ (`SyncAborted`, trước mọi thao tác DB). Lỗi của văn bản chưa qua cổng chỉ được đếm vào báo cáo (`ungated_issues`), không chặn: văn bản đó vốn không được ghi.
2. Dựng phiên bản điều luật và đoạn từ YAML **của các văn bản đã qua cổng** (mục 6.1), tính `content_hash` từng đoạn. Văn bản chưa qua cổng coi như không có: đoạn cũ của nó (nếu có) bị xóa ở bước 4.
3. Đọc các `content_hash` đã có trong DB. Chỉ embed đoạn có hash chưa có (`purpose="retrieval.index"`), theo lô, ngoài transaction.
4. Một transaction: upsert `law_documents` theo `law` và `law_article_versions` theo `version_id`; xóa những dòng `law_documents` và phiên bản không còn trong tập văn bản đã qua cổng, kể cả văn bản vừa bị bỏ cổng (đoạn của chúng xóa theo `ON DELETE CASCADE`); insert đoạn mới; xóa đoạn trong `to_delete`; cập nhật `law_index_meta`. Không xóa rồi ghi lại hai bảng đầu: `ON DELETE CASCADE` sẽ xóa luôn các đoạn được giữ (kèm vector đã embed), làm mất tính đồng bộ tăng dần.
5. In số văn bản đồng bộ và bỏ qua (kèm lý do: chưa xác nhận số hiệu, chưa duyệt), số đoạn thêm, giữ, xóa, số token đã embed. Cờ `--dry-run` chỉ in, kèm số token ước lượng sẽ embed; không gọi embedding, không ghi.

- Người dùng chạy từ máy dev với `DATABASE_URL` trỏ tới Neon. Không chạy khi container khởi động, để đánh thức máy không bao giờ kéo theo việc embed.
- **Quota khi embed cả kho (Claude đề xuất, số thật in bởi `--dry-run`).** Bản trước ước lượng ba luật cỡ 0,6 triệu token; kho đầy đủ ước lượng khoảng 2 triệu token, tức khoảng 2.150 neuron, khoảng 22% của 10.000 neuron/ngày miễn phí (`bge-m3` 1.075 neuron mỗi triệu token, mục 4). Một lần đồng bộ trong một ngày là đủ, và vẫn dưới trần `tokens_per_day = 8000000` dùng chung với truy vấn lúc chạy. Với lô 64 đoạn, 15.000 đoạn là khoảng 235 request, xa giới hạn 3.000 request/phút. Nếu `--dry-run` báo trên 6 triệu token, đồng bộ theo từng nhóm văn bản qua nhiều ngày (cổng ở mục 6.1 cho phép việc này).
- Compute Neon: đồng bộ chạy vài phút mỗi lần, không đáng kể so với 100 CU-giờ/tháng.
- Sửa một điều chỉ embed vài đoạn.

## 9. `HybridLawStore`

Cài `LawStore` (spec agent §9.3) trên Postgres. Khi khởi động: đọc `law_index_meta`, đọc `tokens` để dựng BM25 trong RAM. Dense và `get` truy vấn Postgres mỗi lần gọi.

Cập nhật không cần deploy lại: mỗi lần `search` hoặc `get`, nếu lần kiểm cuối đã quá 60 giây thì đọc lại `law_index_meta.corpus_hash`; khác giá trị đang giữ thì dựng lại BM25 **(Claude đề xuất)**.

### 9.1. `EmbeddingClient` (`src/llm/embeddings.py`)

```python
class EmbeddingClient(Protocol):
    async def embed(self, purpose: str, texts: list[str]) -> list[list[float]]: ...
```

- Cấu hình trong `config/llm.yaml`, mục `embeddings` **(Claude đề xuất)**:

```yaml
embeddings:
  providers:
    cloudflare:
      base_url: "https://api.cloudflare.com/client/v4/accounts/${CLOUDFLARE_ACCOUNT_ID}/ai/v1"
      api_key_env: CLOUDFLARE_API_TOKEN
      model: "@cf/baai/bge-m3"
      trains_on_data: false
      rpm: 3000
      tokens_per_day: 8000000     # dưới mức 10.000 neuron/ngày
  routes:
    retrieval.index: [cloudflare]
    retrieval.query: [cloudflare]
```

- Adapter dùng SDK `openai` (`AsyncOpenAI` với `base_url`), như adapter LLM (plan agent Task 10).
- Chỉ provider `trains_on_data: false` được nằm trong `routes` của `retrieval.query` **(Claude đề xuất)**. Lý do: `LawStore.search` không nhận `content_origin`, và truy vấn có thể là nội dung upload. Nạp cấu hình vi phạm thì báo lỗi khởi động.
- Đếm request và token qua `UsageStore` (theo phút, theo ngày). Sắp chạm `tokens_per_day` thì không gọi nữa, trả lỗi `quota`.
- Timeout 3 giây, thử lại 1 lần **(Claude đề xuất)**. Đường truy vấn nằm trong vòng lặp agent, không nên chờ lâu.
- Trace mỗi lời gọi: `purpose`, `provider`, `model`, `n_texts`, `tokens_in`, `latency_ms`, `ok`, `error_code`. Không ghi văn bản.

### 9.2. `search(query, on_date, k, prefer_laws)`

1. NFC, cắt khoảng trắng.
2. Lọc đoạn có phiên bản hiệu lực tại `on_date` (`effective_from <= on_date` và (`effective_to` rỗng hoặc `on_date <= effective_to`)). Lọc **trước** khi xếp hạng, nên k kết quả đều hợp lệ.
3. BM25 trên các đoạn đã lọc, lấy top 50.
4. Dense: embed truy vấn (cache trong bộ nhớ, mục 9.4), chạy câu SQL ở mục 8.2, lấy top 50. Lỗi embedding thì bỏ bước này (mục 9.3).
5. Gộp hai danh sách bằng Reciprocal Rank Fusion ở mức đoạn: `score = Σ 1/(60 + rank)`.
6. Gộp về điều: điểm của điều là điểm cao nhất trong các đoạn của nó; `snippet` là đoạn đó, cắt 300 ký tự.
7. `prefer_laws`: cộng thêm `prefer_bonus` vào điểm của điều thuộc các văn bản đó; không lọc cứng (spec agent §7.2). `prefer_bonus` mặc định `1/(60+5)` (tương đương tăng khoảng vài hạng), chỉnh bằng recall@k **(Claude đề xuất)**. Với kho nhiều văn bản, `prefer_laws` quan trọng hơn để tránh kéo điều của văn bản không liên quan (ví dụ Luật Đất đai cho hợp đồng mua bán hàng hóa); `rules/law_priority.yaml` cần có mục cho các văn bản mới (mục 14).
8. Trả k `ArticleHit(law, article, label, title, snippet, score)`.

### 9.3. Hạ chế độ

| Tình huống | Chế độ | Ghi lại |
|---|---|---|
| Embedding lỗi mạng, 5xx, 429, timeout sau 1 lần thử lại | `bm25_only` cho truy vấn đó | Trace `retrieval.search`: `mode`, `fallback_reason` |
| Hết `tokens_per_day` | `bm25_only` tới hết ngày (UTC) | Như trên, `fallback_reason="quota"` |
| `law_index_meta.embedding_model` hoặc `dim` lệch cấu hình | `bm25_only` cho tới khi đồng bộ lại | Log lỗi (chỉ metadata) |
| Bảng luật rỗng | `search` trả rỗng, `get` trả `None`; `/api/health` báo `laws: empty` | Log lỗi khi khởi động |
| Postgres không truy cập được | Ném `AgentError(code="law_store_unavailable", retryable=True)` | Cả backend cũng không chạy được khi đó (session nằm trong Postgres) |

Agent không thấy khác biệt ở interface. Trace của mỗi lần `search` ghi `mode`, `k`, `n_hits`, `latency_ms`, `fallback_reason`; không ghi truy vấn. `run_finished.stats` có thể thêm số lần `bm25_only` **(Claude đề xuất)**.

### 9.4. Cache truy vấn

LRU trong bộ nhớ tiến trình, 512 mục, khóa là SHA-256 của truy vấn đã chuẩn hóa, giá trị là vector **(Claude đề xuất)**. Không ghi đĩa, không ghi Postgres. Mất khi máy ngủ, chấp nhận được.

### 9.5. `get(law, article, on_date)`

- `normalize_law`, `normalize_article` (plan agent Task 8), một câu SQL tìm phiên bản hiệu lực tại `on_date` trong `law_article_versions`, trả `Article(law, article, label, title, text, effective_from, effective_to)`; không có thì `None`.
- `label` = `"Điều {article} {short_label}"` (ví dụ "Điều 301 Luật Thương mại 2005").
- Không gọi embedding.

## 10. Bảo mật dữ liệu

- Truy vấn chỉ tồn tại trong bộ nhớ: không vào log, trace, file, Postgres. Cache chỉ giữ hash và vector.
- Truy vấn gửi tới Cloudflare là nội dung hợp đồng; chỉ được phép vì Cloudflare không train và không lưu đầu vào (mục 4). Không bật AI Gateway logging/caching hay chế độ batch cho `retrieval.query`.
- Bảng `law_*` chỉ chứa luật, không có dữ liệu người dùng. Câu SQL tìm kiếm chỉ mang vector truy vấn.
- API key nằm trong `.env`; `.env.example` thêm `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` với giá trị giả.

## 11. Đo retrieval

### 11.1. Bộ câu hỏi

`evals/retrieval/queries.yaml`, 120–150 câu **(Claude đề xuất; bản trước 60–100 câu cho ba luật)**:

```yaml
- id: q001
  query: "<đoạn điều khoản hợp đồng tự soạn, hoặc câu hỏi bằng ngôn ngữ luật>"
  style: clause            # clause | legal (giống truy vấn code gọi hay LLM viết lại)
  on_date: 2026-09-15
  group: L1                # nhóm L1–L5, B1–B5 (README §2)
  expected:
    - {law: "36/2005/QH11", article: "301"}
  status: draft            # draft | reviewed | rejected
  reviewed_by: null
```

- LLM soạn nháp từ **nguyên văn trong `laws/`**: chọn một điều, viết một điều khoản hợp đồng giả hoặc câu hỏi làm điều đó trở thành căn cứ. Không soạn từ trí nhớ về luật. Hợp đồng trong câu hỏi là văn bản tự soạn, không lấy từ hợp đồng thật (`CLAUDE.md` mục 7).
- **Người dùng duyệt từng câu** (`status: reviewed`). Chỉ câu `reviewed` được tính điểm.
- Phủ đều hai kiểu `clause` và `legal`, và các nhóm L1–L5, B1–B5 có căn cứ trong kho.
- **Phủ mọi văn bản (Claude đề xuất):** mỗi văn bản ở mục 2.1 có ít nhất 4 câu `reviewed`; Bộ luật Dân sự, Luật Thương mại, Bộ luật Lao động mỗi văn bản ít nhất 15 câu. Có ít nhất 10 câu mà điều mong đợi nằm ở văn bản khác văn bản "hiển nhiên" theo loại hợp đồng (ví dụ hợp đồng dịch vụ có căn cứ trong Luật Bảo vệ dữ liệu cá nhân), để đo nhiễu giữa các văn bản.
- `on_date` mặc định `2026-09-15`: sau ngày hiệu lực của các văn bản mới nhất có ngày trong mục 2.1, trước mọi ngày cắt ở mục 6.3. Nếu phiên bản điều mong đợi không có hiệu lực tại ngày đó, `draft_queries.py` lấy `effective_from` của phiên bản **(Claude đề xuất)**.
- Có ít nhất 10 câu kiểm lọc ngày, kỳ vọng điều mong đợi **không** xuất hiện (`expected: []`, `must_not: [...]`), phủ: ngày sau mỗi ngày cắt ở mục 6.3 (Bộ luật Lao động từ 01/3/2027; Luật Thương mại, Luật Bảo vệ quyền lợi người tiêu dùng từ 01/7/2027); ngày trước `effective_from` của một điều đã bị sửa (ngoại lệ từ chú thích văn bản hợp nhất); ngày trước `effective_from` của một văn bản mới (ví dụ Luật Xây dựng 2025).

### 11.2. Chỉ số và công cụ

- `scripts/eval_retrieval.py` chạy bộ câu hỏi qua ba chế độ (`bm25`, `dense`, `hybrid`) và các cách tách từ ở 8.3. Ghi thêm độ trễ trung bình và p95 của nhánh dense, làm số liệu cho quyết định thêm HNSW (mục 8.2).
- Chỉ số: recall@5, recall@10, MRR, tính chung và **theo từng văn bản** của điều mong đợi; tỉ lệ vi phạm `must_not` (phải bằng 0).
- Ghi `evals/results/retrieval-YYYY-MM-DD.json` kèm `corpus_hash`, `model`, `tokenizer`, `prefer_bonus`. Bảng so sánh ba chế độ đưa vào README khi có kết quả đầu tiên.
- Chưa đặt ngưỡng đạt. Lần chạy đầu tiên là baseline; mỗi lần sửa retrieval chạy lại và ghi trước/sau (`CLAUDE.md` mục 11).

## 12. Test

Không gọi mạng ngoài. Embedding trong test dùng `FakeEmbeddingClient` (vector xác định từ hash của văn bản). Test Postgres chạy khi có `TEST_DATABASE_URL` có pgvector, như backend (`pytest.mark.skipif`).

| Phần | Test |
|---|---|
| `parse.py` | HTML giả có `Điều 8.`, `ĐIỀU 8:`, khoản `1.`, điểm `a)`, điều không có khoản, số điều có chữ, dòng `Mục 1`, phần "Phụ lục" (không vào `parsed`); văn bản NFD vào thành NFC |
| Chú thích văn bản hợp nhất | HTML giả kiểu văn bản hợp nhất: điều được sửa sinh override `effective_from` với `origin: vbhn_footnote`; điều bị bãi bỏ sinh `effective_to`; chú thích thiếu ngày sinh override thiếu ngày; chạy lại không ghi đè mục `manual` hay mục đã duyệt |
| `validate.py` | Mỗi điều kiện thất bại ở mục 7 có một fixture vi phạm, gồm `override_incomplete`, `amendment_unaccounted`, slug sai quy ước |
| `corpus.py` | Override theo khoảng và `"*"`; nhiều override cùng điều lấy `effective_from` muộn nhất và `effective_to` sớm nhất, không phụ thuộc thứ tự; hai phiên bản liền nhau; chồng khoảng bị từ chối |
| Slug | `"145/2020/NĐ-CP"` cho `145-2020-nd-cp`; `normalize_law("145/2020/nđ-cp") == "145/2020/NĐ-CP"` |
| Lọc ngày | `on_date` đúng bằng `effective_to` vẫn trả; ngày sau đó không trả; ngày trước `effective_from` không trả; cả `search` và `get` |
| `search` | Lọc trước xếp hạng (k kết quả đều hợp lệ); gộp đoạn về điều; `prefer_laws` đổi thứ tự nhưng không loại điều khác |
| Hạ chế độ | Embedding ném lỗi, 429, hết quota, `law_index_meta` lệch model: `search` vẫn trả kết quả, trace ghi `mode="bm25_only"` |
| Bảo mật | Sau một lượt `search`, trace và log không chứa chuỗi truy vấn; cấu hình có provider `trains_on_data: true` trong `retrieval.query` bị từ chối |
| `sync_db.py` | Lần đầu embed mọi đoạn; chạy lại không đổi gì thì embed 0 đoạn; sửa một khoản thì embed đúng 1 đoạn và xóa đoạn cũ; xóa một điều thì xóa đoạn của nó; `--dry-run` không ghi; validate lỗi thì không ghi; văn bản chưa `number_confirmed` hoặc chưa `reviewed_by` không vào DB |
| BM25 cỡ kho thật | Kho giả 15.000 đoạn sinh ngẫu nhiên: chỉ mục dựng dưới 3 giây, kích thước dưới 64 MB (đo bằng `tracemalloc`) |
| Lọc ngày ở nhánh dense | Kho giả có nhiều đoạn hết hiệu lực nằm sát truy vấn: `search` vẫn trả đủ k điều hợp lệ |
| Cập nhật nóng | Đồng bộ lại khi store đang chạy: sau 60 giây `search` thấy dữ liệu mới mà không khởi động lại |
| Dọn dữ liệu | Job dọn 7 ngày của backend không xóa dòng nào trong bảng `law_*` |
| Tương thích | Cùng một bộ test hợp đồng `LawStore` chạy trên `InMemoryLawStore` và `HybridLawStore` (kho giả nạp bằng `sync_db.py` vào DB test) |

Kho giả cho test vẫn là `tests/fixtures/laws/` (văn bản giả "01/2026/TEST", spec agent §9.3).

## 13. Thứ tự triển khai

Plan của spec này chạy **sau** plan agent Task 8 (`ArticleHit`, `Article`, `normalize_*`, `InMemoryLawStore` và test), Task 10 (`src/llm/`: cấu hình, `UsageStore`, `TraceSink`, adapter tương thích OpenAI), và task dựng Postgres + Alembic của plan backend **(Claude đề xuất)**. Plan không tạo bản giả của các phần đó, để không lệch interface. Bước 1–5 của pipeline nạp (`fetch`, `parse`, `validate`, `review_sheet`, duyệt) không phụ thuộc gì, có thể làm song song.

Phần nạp dữ liệu thật chạy theo thứ tự văn bản ở mục 7.1, mỗi văn bản một vòng bước 1–6. Đo baseline recall@k chỉ chạy khi mọi văn bản ở mục 2.1 đã qua cổng đồng bộ và bộ câu hỏi đã duyệt.

## 14. Thay đổi ở tài liệu khác

Khi spec này được duyệt, sửa trong cùng thay đổi:

- `CLAUDE.md` mục 2, 5.1 (H5), 5.3 (H5), 10 (lệnh nạp luật).
- `docs/tech-stack.md` mục 3.5; `docs/architecture.md` dòng LawStore và bảng "chưa chốt".
- Plan agent Task 8: thêm ghi chú `HybridLawStore` thay `InMemoryLawStore` khi chạy thật. `rules/law_priority.yaml` hiện chỉ có ba văn bản; cần thêm mục cho các văn bản mới theo loại hợp đồng (mã loại hợp đồng lấy từ `rules/codes.yaml`, spec quy tắc). Việc này thuộc spec quy tắc và plan agent, không sửa trong thay đổi này.

Bản sửa bỏ chia đợt (2026-12-04) chạm thêm các tài liệu sau. Chỉ ghi chú ở đây, người dùng quyết định sửa:

- Spec quy tắc mục 2, 3: "kho luật đợt 1 chỉ có ba văn bản" không còn đúng; phần "Không làm" (quy tắc cho Nghị định 293/2025/NĐ-CP, Luật KDBĐS, người tiêu dùng, dữ liệu cá nhân, "thêm sau khi kho có văn bản đó") có thể đưa vào phạm vi. Phạm vi quy tắc giữ nguyên tới khi người dùng quyết định.
- Quy tắc `TM-301-PENALTY-CAP` (README §5.4, spec quy tắc) có `effective_to: 2027-12-31`, nhưng Đ.301 trong kho chỉ hiệu lực đến 30/6/2027 do override cắt cả văn bản (mục 6.3). Theo phản mục tiêu của spec quy tắc (căn cứ hết hiệu lực trong khoảng hiệu lực của quy tắc), kiểm tra quy tắc sẽ báo lỗi. Người dùng chọn: rút `effective_to` của quy tắc về 2027-06-30, hoặc cho kiểm tra đó chấp nhận căn cứ hết hiệu lực sớm hơn.
- Tương tự với mọi quy tắc trích Bộ luật Lao động có `effective_to` sau 28/02/2027 hoặc không có `effective_to`.
- README §4 ("Gợi ý thứ tự làm") và §6 (Giai đoạn 1 chỉ ghi ba luật).
- Spec Eval (phiên khác đang viết): bộ câu hỏi recall@k đổi cỡ thành 120–150 câu, có chỉ số theo từng văn bản (mục 11).
- Spec và plan backend: `build_services` dựng `HybridLawStore` trên cùng engine Postgres; `Dockerfile` không copy `laws/` hay `tests/fixtures/laws/`; job dọn dữ liệu bỏ qua bảng `law_*`; `/api/health` thêm trạng thái kho luật; `.env.example` thêm hai biến Cloudflare.

## 15. Quyết định

Người dùng đã chốt (2026-12-04):

1. Nạp luật kiểu lai: script tải và tách toàn văn; hiệu lực từng điều khai báo tay, người dùng duyệt.
2. Embedding bằng Cloudflare Workers AI `@cf/baai/bge-m3`; BM25 luôn chạy; lỗi thì chỉ dùng BM25.
3. Bộ câu hỏi recall@k do LLM soạn nháp, người dùng duyệt từng câu.
4. Mỗi luật một văn bản hiện hành; điều đã bị sửa hiệu lực từ ngày sửa đổi; ngày ngoài phạm vi thì `get` trả `None` (mục 6.1).
5. Đưa ngày hết hiệu lực Chương VII Luật Thương mại (Đ.292–319, đến hết 31/12/2027) vào bản đầu, ghi số hiệu luật sửa đổi là chưa xác nhận (mục 6.3).
6. Plan chạy sau plan agent Task 8 và Task 10 (mục 13).
7. Vector lưu bằng pgvector trên Neon; YAML trong git là nguồn sự thật; đồng bộ chỉ embed đoạn mới hoặc đổi chữ (mục 8.4, 8.5).
8. Không tạo index HNSW ở bản đầu; quét tuần tự chính xác; thêm HNSW khi kho vượt khoảng 50.000 đoạn hoặc dense chậm hơn 50 ms (mục 8.2). **Sửa 2026-12-16:** đã thêm HNSW (migration 0003) khi đo thấy dense p95 ≈ 1,8 giây trên 9.398 đoạn.
9. Không chia đợt: nạp ngay mọi luật và nghị định trong README §4 (mục 2.1). Luật sửa đổi chưa xác nhận số hiệu vẫn không nạp nguyên văn.
10. Hiệu lực mặc định theo cả văn bản; ngoại lệ sinh nháp từ chú thích văn bản hợp nhất, người dùng chỉ duyệt ngoại lệ; không đọc được chú thích thì dùng ngày sàn (mục 6.3).
11. Cắt hiệu lực cả văn bản ở ngày trước ngày luật sửa đổi chưa nạp có hiệu lực: 36/2005/QH11 và 19/2023/QH15 đến hết 30/6/2027, 45/2019/QH14 đến hết 28/02/2027 (mục 6.3).
12. Luật Sở hữu trí tuệ vẫn nạp; số hiệu gốc đọc từ vbpl.vn khi tải, người dùng xác nhận trước khi đồng bộ (mục 2.1).

Claude đề xuất, chờ duyệt:

9. Bố cục `laws/` (`sources`, `raw`, `parsed`, `effective`, `review`) và quy ước `<slug>`.
10. Đoạn theo khoản, trả về theo điều (điểm cao nhất).
11. Bốn bảng `law_*` qua migration Alembic chung với backend; job dọn 7 ngày không đụng tới.
12. BM25 trong Python, token lưu ở `law_chunks.tokens`, chỉ mục dựng trong RAM khi khởi động; kiểm `corpus_hash` mỗi 60 giây để cập nhật nóng.
13. So ba cách tách từ bằng recall@k, ưu tiên cách không cần thư viện.
14. RRF hằng số 60; `prefer_bonus` mặc định `1/65`.
15. Chỉ provider `trains_on_data: false` được dùng cho `retrieval.query`.
16. Timeout 3 giây, thử lại 1 lần, rồi `bm25_only`.
17. Cache LRU 512 mục chỉ trong bộ nhớ.
18. Cấu hình embedding nằm trong `config/llm.yaml`.

Claude đề xuất trong bản sửa bỏ chia đợt, chờ duyệt:

19. Slug bỏ dấu (`145-2020-nd-cp`); thêm trường `doc_type`, `known_amendments`, `number_confirmed`, `reviewed_by` trong `sources.yaml` (mục 5, 6.1).
20. Cổng đồng bộ: chỉ văn bản đã xác nhận số hiệu và đã duyệt mới vào Postgres (mục 6.1).
21. Gộp override: `effective_from` muộn nhất, `effective_to` sớm nhất; override `"*"` cho cả văn bản (mục 6.3).
22. Kiểm `amendment_unaccounted` đối chiếu luật sửa đổi đã biết với override (mục 6.3).
23. Không nạp phụ lục và bảng của nghị định (mục 2).
24. Thứ tự nạp theo sáu nhóm ở mục 7.1.
25. Chỉ mục BM25 gọn bằng `array`, mục tiêu dưới 64 MB (mục 8.3); đổi sang `halfvec` nếu bảng luật vượt 300 MB (mục 8.2).
26. Bộ câu hỏi 120–150 câu, tối thiểu theo văn bản, `on_date` mặc định `2026-09-15`, ít nhất 10 câu lọc ngày; chỉ số theo từng văn bản (mục 11).

## 16. Còn mở

Kết quả đã kiểm (tra ngày 2026-12-04): Neon free có 1 GB/project, 100 CU-giờ/tháng; danh sách extension của Neon ghi pgvector 0.8.7 (có `halfvec`) và không có `pg_search`; giá `bge-m3` trên Cloudflare không đổi (mục 3, 4, 8). Kiểm lại trên database dự án ngày 2026-12-09: `pg_available_extensions` có `pg_search` (chưa cài) — quyết định giữ BM25 tự cài trong RAM (mục 8.3) không đổi; `pg_extension` cho pgvector `0.8.7` và kiểu `halfvec` tồn tại.

- Ngày hiệu lực của từng văn bản chưa ghi ở mục 2.1 (gồm 91/2015/QH13, 45/2019/QH14, Nghị định 145/2020/NĐ-CP, Nghị định 210/2026/NĐ-CP); dùng văn bản gốc hay văn bản hợp nhất cho từng văn bản; văn bản hợp nhất đã cập nhật tới lần sửa mới nhất chưa (kiểm khi nạp, người dùng duyệt).
- Số hiệu gốc của Luật Sở hữu trí tuệ 2005; số hiệu các luật năm 2024–2025 sửa Luật Đất đai (lấy từ chú thích văn bản hợp nhất, người dùng xác nhận).
- Cấu trúc HTML vbpl.vn **(đã kiểm 2026-12-07):** nội dung trong chunk `self.__next_f.push` dạng escape, lớp `prov-article`, `prov-content`, `prov-chapter`. Định dạng chú thích sửa đổi trên văn bản hợp nhất thật vẫn cần kiểm; vbpl.vn có chặn tải tự động không.
- Số chiều vector của `bge-m3` **(đã kiểm 2026-12-09):** 1024 (đồng bộ thật vào `law_index_meta`: model `@cf/baai/bge-m3`, dim 1024). Giới hạn mỗi request **(đo thật 2026-12-09):** tổng 60.000 token/request — batch 64 đoạn dài bị trả 400, nên `sync` chia lô theo ngân sách 24.000 ký tự (xem `MAX_BATCH_CHARS` trong `src/retrieval/sync.py`).
- Phiên bản pgvector thật trên database Neon của dự án **(đã kiểm 2026-12-09):** `extversion` 0.8.7; có kiểu `halfvec`.
- Độ trễ nhánh dense trên kho đầy đủ (mục 8.2, đo 2026-12-16/17 trên 149 câu `syllable_bigram`, embedding pre-warm/cache ấm; `evals/results/retrieval-2026-12-16.json`, `retrieval-2026-12-17.json`): trước HNSW dense mean/p95 1822/1802 ms, hybrid 1763/1799 ms; sau HNSW (migration 0003, `ef_search=100`, `iterative_scan='strict_order'`) dense 2428/2805 ms, hybrid 2384/2538 ms. Recall@10 giữ nguyên: dense 0.9586, hybrid 0.9448, bm25 0.7862; `must_not` 0 vi phạm ở mọi tổ hợp. Probe raw asyncpg 6 worker (145 câu) đo ~240 ms/câu khi ấm và `ef=60/100` cho recall@10 bằng quét exact (0.9586); số của `eval_retrieval` (SQLAlchemy engine, `pool_pre_ping`, mỗi lần đo qua vài round-trip tới Neon) cao hơn do round-trip mạng/độ ổn định của Neon, không phải do chỉ mục. Vẫn > 50 ms nên báo người dùng (đã báo; HNSW đã thêm). So tokenizer (2026-12-17): hybrid recall@10 `syllable_bigram` 0.9448, `underthesea` 0.9448, `pyvi` 0.9379; bm25 0.7862/0.7655/0.7724 → giữ `syllable_bigram@1` (chênh dưới 0,02 so với cách tốt nhất). Dung lượng thật của bảng `law_*` **(đo 2026-12-09):** 73 MB cho 9.398 đoạn (`law_chunks`), 2.811 phiên bản điều (`law_article_versions`); kho đã đồng bộ đủ 18 văn bản (`law_index_meta.synced_at` 2026-12-09 04:41 UTC, tokenizer `syllable_bigram@1`), dry-run sau đó thêm 0/xóa 0.
- Bộ nhớ chỉ mục BM25 trên kho thật **(đo 2026-12-09):** 9.398 đoạn, từ vựng 62.586, dựng chỉ mục 0,72 giây; working set của tiến trình sau khi dựng và dọn rác là 228 MB (trước khi dựng 67 MB) — dưới ngân sách 512 MB, không phải đổi `halfvec` hay cắt bigram. Lần lấy đoạn đầu tiên mất 112 giây vì compute Neon có thể đang ngủ (đo lại khi ấm sẽ thấp hơn); kho giả 15.000 đoạn phân bố Zipf trước đó đo khoảng 150 MB (2026-12-06) vẫn là mốc so sánh thận trọng.
- Điều 15 Luật Sở hữu trí tuệ (50/2005/QH11) khoản 2 nguyên văn **(đã kiểm 2026-12-07 trên `laws/raw/50-2005-qh11.html`):** "Văn bản quy phạm pháp luật, văn bản hành chính, văn bản khác thuộc lĩnh vực tư pháp và bản dịch chính thức của văn bản đó."
- Số hiệu và nội dung luật sửa đổi Luật Thương mại (13/11/2026) và luật sửa đổi Bộ luật Lao động (21/11/2026); điều khoản chuyển tiếp về trần 8% (README §4). Khi có, thay override cắt cả văn bản bằng ngoại lệ theo từng điều.
- Luật Đất đai (sửa đổi) trong chương trình Kỳ họp 2 khóa XVI: theo dõi; khi được thông qua thì thêm override cắt hiệu lực như mục 6.3.
