# vietnamese-contract-risk-agent

AI agent rà soát hợp đồng tiếng Việt. Người dùng tải lên hợp đồng (`.docx` / `.pdf`), agent tự động phân tích đến hết và trả về báo cáo gồm hai phần tách biệt:

1. **Sai luật (`illegal`):** điều khoản trái quy định bắt buộc của pháp luật Việt Nam (còn hiệu lực tại ngày ký), có thể bị vô hiệu hoặc không thi hành được.
2. **Bất lợi (`unfavorable`):** điều khoản hợp pháp nhưng gây thiệt cho một bên. Mỗi điểm ghi rõ bất lợi cho bên nào.

Mỗi vấn đề đều chỉ rõ vị trí trong hợp đồng, trích nguyên văn, nêu căn cứ pháp lý (với lỗi sai luật) và đề xuất cách viết lại.

> **Lưu ý:** Kết quả của agent chỉ mang tính tham khảo, **không thay thế ý kiến tư vấn của luật sư**. Văn bản pháp luật thay đổi thường xuyên, luôn kiểm tra hiệu lực văn bản trước khi áp dụng.

<p align="center">
  <img src="docs/assets/architecture.svg" alt="Kiến trúc tổng thể vietnamese-contract-risk-agent" width="100%" />
</p>
<p align="center">
  <sub>Kiến trúc tổng thể hệ thống · Chi tiết kỹ thuật: <a href="docs/architecture.md">docs/architecture.md</a> · <a href="docs/tech-stack.md">docs/tech-stack.md</a></sub>
</p>

## Tổng quan công nghệ & trạng thái

| Thành phần | Công nghệ chính | Trạng thái |
|---|---|---|
| **Frontend** | React 19, Vite, TypeScript (`strict`), Tailwind CSS v4, shadcn/ui, TanStack Query, Zustand | Xong code (chạy mock MSW, chờ nối backend deploy) |
| **Backend API** | FastAPI, Python 3.12, `uvicorn` (1 worker), Docker, SSE (`fetch` + `ReadableStream`) | Xong code (REST, SSE, quota, jobs; chờ deploy) |
| **AI Agent** | Vòng lặp tự viết (`B1 → B5` + `QA`), 8 tool Pydantic, guardrails đối chiếu nguyên văn | Xong code, đã chạy thử provider thật |
| **Kho luật & RAG** | 18 văn bản luật (9.398 đoạn), BM25 (`syllable_bigram`) + Cloudflare `bge-m3` + `pgvector` HNSW + RRF | Xong & đã tối ưu độ trễ (`recall@10: 0.945`, `must_not: 0`) |
| **Quy tắc cứng** | YAML trong `rules/` & `checklists/`, engine trích dữ kiện + biểu thức AST an toàn | Đã có engine + quy tắc đợt 1 (chờ duyệt phiếu đợt 2) |
| **LLM Gateway** | Adapter tương thích OpenAI, định tuyến theo bước + auto-fallback (Groq, Gemini, OpenRouter, Z.ai, Cohere) | Xong & đã kiểm thử qua `scripts.llm.smoke` |
| **CSDL** | PostgreSQL 16 (Neon) + `pgvector`, SQLAlchemy 2 async (`asyncpg`), Alembic | Đã migrate HNSW & đồng bộ 9.398 đoạn (73 MB) |
| **Kiểm thử & Eval** | `pytest` (1.337 passed), `vitest` (132 passed), `mypy --strict`, `ruff`, bộ chạy eval + LLM judge | Code eval xong; còn duyệt nhãn dataset & chốt baseline |

## Mục lục

1. [Trải nghiệm người dùng](#1-trải-nghiệm-người-dùng)
2. [Agent kiểm tra những gì](#2-agent-kiểm-tra-những-gì)
3. [Báo cáo mẫu](#3-báo-cáo-mẫu)
4. [Văn bản pháp luật làm cơ sở đối chiếu](#4-văn-bản-pháp-luật-làm-cơ-sở-đối-chiếu)
5. [Kiến trúc hệ thống & agent](#5-kiến-trúc-hệ-thống--agent)
6. [Lộ trình](#6-lộ-trình)
7. [Nguồn văn bản pháp luật](#7-nguồn-văn-bản-pháp-luật)
8. [Cài đặt & chạy thử local](#8-cài-đặt--chạy-thử-local)
9. [Đóng góp](#9-đóng-góp)
- [Phụ lục A. Kết quả đo retrieval kho luật](#phụ-lục-a-kết-quả-đo-retrieval-kho-luật)

---

## 1. Trải nghiệm người dùng

<p align="center">
  <img src="docs/assets/user-flow.svg" alt="Luồng trải nghiệm người dùng từ Upload đến Báo cáo và Hỏi tiếp" width="100%" />
</p>

1. **Upload** file `.docx` hoặc `.pdf` có lớp chữ. Bản scan cần OCR, chưa hỗ trợ.
2. **Chọn vai trò (tùy chọn):** bạn là bên nào trong hợp đồng, ví dụ Bên mua, người lao động, bên thuê nhà.
   - Agent luôn báo bất lợi cho **tất cả các bên**, mỗi điểm ghi rõ bất lợi cho bên nào.
   - Nếu bạn chọn vai trò, các điểm bất lợi cho bạn được đưa lên đầu phần Bất lợi.
   - Nếu bạn bỏ qua, phần Bất lợi được nhóm theo từng bên.
3. **Agent tự chạy đến hết, không cần nhập lệnh.** Khi thiếu thông tin, agent không dừng lại để hỏi. Nó dùng giả định hợp lý (ví dụ thiếu ngày ký thì lấy ngày upload) rồi ghi rõ giả định vào đầu báo cáo.
4. **Nhận báo cáo** theo thời gian thực qua SSE với phần **Sai luật** trước, phần **Bất lợi** sau.
5. **Hỏi tiếp** nếu cần, ví dụ: *"Nếu tôi muốn đơn phương chấm dứt thì sao?"* hoặc *"Viết lại Điều 8 giúp tôi"*. Bạn cũng có thể sửa giả định (ví dụ *"Ngày ký là 01/02/2025"*), khi đó agent tự phân tích lại.

---

## 2. Agent kiểm tra những gì

### So sánh hai loại vấn đề

| | Sai luật | Bất lợi |
|---|---|---|
| **Bản chất** | Trái quy định bắt buộc của pháp luật | Hợp pháp, nhưng một bên chịu thiệt |
| **Hậu quả** | Điều khoản hoặc cả hợp đồng có thể vô hiệu; có thể bị xử phạt | Vẫn có hiệu lực, bên chịu thiệt phải chấp nhận nếu đã ký |
| **Gắn với bên nào?** | Không, sai với mọi bên | Có, mỗi điểm ghi rõ bất lợi cho bên nào |
| **Căn cứ** | Bắt buộc trích dẫn điều luật cụ thể còn hiệu lực | Dựa trên thông lệ, so sánh với điều khoản cân bằng; trích luật nếu có liên quan |
| **Mức độ** | Luôn là **Nghiêm trọng** | **Trung bình** hoặc **Thấp** |
| **Thứ tự trong báo cáo** | Đứng đầu | Đứng sau |

### 2.1. Sai luật

Agent chỉ kết luận "sai luật" khi tìm được điều luật cụ thể, **còn hiệu lực tại ngày ký hợp đồng**. Nếu không tìm được căn cứ, vấn đề bị hạ xuống phần Bất lợi hoặc bị loại khỏi báo cáo.

| Nhóm | Ví dụ |
|---|---|
| **L1. Vượt ngưỡng luật định** | Phạt vi phạm hợp đồng thương mại vượt 8% (Đ.301 Luật Thương mại thuộc Chương VII bị bãi bỏ từ 01/01/2028; kho luật cắt hiệu lực đến 30/6/2027 — xem mục 4); lãi suất vay vượt 20%/năm (Đ.468 BLDS); thử việc quá thời hạn hoặc lương thử việc dưới 85% (Đ.25–26 BLLĐ); lương thấp hơn lương tối thiểu vùng; cọc nhà hình thành trong tương lai vượt 5% giá bán (Đ.23 Luật KDBĐS) |
| **L2. Điều khoản bị luật cấm** | Người sử dụng lao động giữ giấy tờ gốc hoặc buộc người lao động đặt cọc (Đ.17 BLLĐ); điều khoản không có hiệu lực trong hợp đồng theo mẫu với người tiêu dùng (Luật BVQLNTD 2023); xử lý dữ liệu cá nhân không có sự đồng ý (Luật BVDLCN 2025) |
| **L3. Sai hình thức** | Thiếu công chứng/chứng thực khi luật bắt buộc, ví dụ mua bán nhà ở; sai loại hợp đồng lao động (Đ.20 BLLĐ) |
| **L4. Sai chủ thể / thẩm quyền** | Người ký không phải người đại diện theo pháp luật và không có giấy ủy quyền; chủ thể không đủ điều kiện kinh doanh BĐS |
| **L5. Nội dung vô hiệu** | Mục đích hoặc nội dung vi phạm điều cấm của luật, trái đạo đức xã hội (Đ.123 BLDS); giao dịch giả tạo (Đ.124 BLDS) |

### 2.2. Bất lợi

Agent đánh giá các điều khoản **từ phía từng bên**, so sánh với một điều khoản cân bằng thông thường. Mỗi điểm bất lợi ghi rõ bên chịu thiệt. Một số điểm, như mâu thuẫn nội bộ hay ngôn ngữ mơ hồ, có thể bất lợi cho cả hai bên.

| Nhóm | Ví dụ | Mức độ thường gặp |
|---|---|---|
| **B1. Mất cân bằng quyền lợi** | Chỉ một bên được đơn phương chấm dứt hoặc sửa đổi; một bên được miễn trừ toàn bộ trách nhiệm; một bên bồi thường không giới hạn; phạt chỉ áp dụng một chiều | Trung bình |
| **B2. Thiếu điều khoản bảo vệ** | Không có bất khả kháng, giải quyết tranh chấp, luật áp dụng, bảo mật, bảo hành, thời hạn thanh toán, điều kiện nghiệm thu | Trung bình / Thấp |
| **B3. Ngôn ngữ mơ hồ** | "trong thời gian hợp lý", "theo quyết định của Bên A", "các chi phí phát sinh khác" không có giới hạn | Trung bình / Thấp |
| **B4. Mâu thuẫn nội bộ** | Số tiền bằng số và bằng chữ khác nhau; hai điều khoản quy định khác nhau về cùng một việc; phụ lục trái với hợp đồng chính | Trung bình |
| **B5. Bất lợi về thủ tục** | Giải quyết tranh chấp tại nơi xa một bên; trọng tài tốn kém với hợp đồng giá trị nhỏ; thời hạn khiếu nại quá ngắn | Thấp |

Một điều khoản có thể vừa sai luật vừa bất lợi. Khi đó agent xếp nó vào **Sai luật** và ghi thêm ảnh hưởng bất lợi trong phần giải thích.

---

## 3. Báo cáo mẫu

Ví dụ báo cáo cho hợp đồng mua bán hàng hóa. Người dùng chọn vai trò **Bên mua**.

```markdown
# Báo cáo rà soát: Hợp đồng mua bán thiết bị số 12/2026/HĐMB

Loại hợp đồng: Mua bán hàng hóa (thương mại)
Ngày ký:       15/03/2026 (áp dụng luật có hiệu lực tại ngày này)
Vai trò:       Bên mua
Giả định:      Không có

Tóm tắt: 2 lỗi sai luật; 4 điểm bất lợi (Bên mua: 2, Bên bán: 1, cả hai bên: 1)

## Phần 1. Sai luật

### [L1 · Nghiêm trọng] Điều 8, khoản 2: Mức phạt vượt trần luật định
> "Bên vi phạm nghĩa vụ giao hàng phải chịu phạt 15% giá trị hợp đồng."

- Căn cứ: Điều 301 Luật Thương mại 2005 (36/2005/QH11): mức phạt không quá 8% giá trị
  phần nghĩa vụ bị vi phạm.
- Vì sao sai: Mức 15% vượt trần 8%, và tính trên toàn bộ giá trị hợp đồng thay vì
  phần nghĩa vụ bị vi phạm.
- Hậu quả: Phần vượt 8% không được tòa án/trọng tài chấp nhận.
- Đề xuất viết lại: "Bên vi phạm nghĩa vụ giao hàng phải chịu phạt 8% giá trị phần
  hàng hóa giao chậm hoặc không giao."

### [L4 · Nghiêm trọng] Phần ký kết: Người ký không có thẩm quyền rõ ràng
...

## Phần 2. Bất lợi

### Bất lợi cho Bên mua (vai trò của bạn)

#### [B1 · Trung bình] Điều 11: Chỉ Bên bán được đơn phương chấm dứt
> "Bên bán có quyền đơn phương chấm dứt hợp đồng bằng văn bản báo trước 07 ngày."

- Vì sao bất lợi: Bên mua không có quyền tương ứng, kể cả khi Bên bán giao hàng chậm.
- Đề xuất: Bổ sung quyền đơn phương chấm dứt cho Bên mua khi Bên bán chậm giao hàng
  quá 15 ngày, kèm quyền đòi hoàn tiền đã thanh toán.

#### [B2 · Thấp] Thiếu điều khoản bảo hành
...

### Bất lợi cho Bên bán

#### [B1 · Trung bình] Điều 6: Bên mua được trả lại hàng không cần lý do trong 60 ngày
...

### Bất lợi cho cả hai bên

#### [B4 · Trung bình] Điều 3 và Điều 5: Mâu thuẫn thời hạn thanh toán
...

---
Các trích dẫn pháp luật đã được đối chiếu với nguyên văn tại ngày 15/03/2026.
Báo cáo mang tính tham khảo, không thay thế tư vấn của luật sư.
```

<details>
<summary><strong>Xem schema JSON đầu ra (tích hợp hệ thống)</strong></summary>

```json
{
  "contract_type": "mua_ban_hang_hoa",
  "signed_date": "2026-03-15",
  "user_party": "ben_mua",
  "parties": [
    {"id": "p1", "name": "Công ty TNHH Minh An", "role_code": "ben_mua", "is_user": true},
    {"id": "p2", "name": "Công ty CP Thiết bị Bình Phú", "role_code": "ben_ban", "is_user": false}
  ],
  "assumptions": [],
  "findings": [
    {
      "id": "f1",
      "category": "illegal",
      "group": "L1",
      "severity": "critical",
      "title": "Mức phạt vượt trần luật định",
      "clause_id": "c14",
      "location": "Điều 8, khoản 2",
      "quote": "Bên vi phạm nghĩa vụ giao hàng phải chịu phạt 15% giá trị hợp đồng.",
      "legal_basis": [{"law": "36/2005/QH11", "article": "301", "label": "Điều 301 Luật Thương mại 2005"}],
      "disadvantaged_parties": [],
      "explanation": "Mức 15% vượt trần 8%...",
      "suggestion": "Bên vi phạm nghĩa vụ giao hàng phải chịu phạt 8%...",
      "confidence": "high",
      "source": "rule",
      "rule_id": "TM-301-PENALTY-CAP"
    },
    {
      "id": "f3",
      "category": "unfavorable",
      "group": "B1",
      "severity": "medium",
      "title": "Chỉ Bên bán được đơn phương chấm dứt",
      "clause_id": "c21",
      "location": "Điều 11",
      "quote": "Bên bán có quyền đơn phương chấm dứt hợp đồng bằng văn bản báo trước 07 ngày.",
      "legal_basis": [],
      "disadvantaged_parties": ["p1"],
      "explanation": "Bên mua không có quyền tương ứng...",
      "suggestion": "Bổ sung quyền đơn phương chấm dứt cho Bên mua...",
      "confidence": "medium",
      "source": "llm",
      "rule_id": null
    }
  ]
}
```

</details>

Ý nghĩa từng trường và quy tắc độ tin cậy: [spec agent](docs/superpowers/specs/2026-12-03-agent-design.md) mục 13.

---

## 4. Văn bản pháp luật làm cơ sở đối chiếu

Kho luật đã nạp đủ **18 văn bản** (9.398 đoạn) trong `laws/` và đồng bộ lên PostgreSQL (`pgvector`). Tình trạng hiệu lực tra cứu ngày **03/12/2026**. Một số luật mới thông qua chưa công bố số hiệu, cần đối chiếu Công báo trước khi đưa vào quy tắc.

### Thay đổi lớn cần lưu ý

- **Luật Thương mại sẽ bỏ chế tài và trần phạt 8%.** Ngày 13/11/2026, Quốc hội thông qua Luật sửa đổi, bổ sung Luật Thương mại, Luật Cạnh tranh, Luật Quản lý ngoại thương và Luật Bảo vệ quyền lợi người tiêu dùng.
  - Luật có hiệu lực chung từ **01/7/2027**.
  - Từ **01/01/2028**, Chương VII Luật Thương mại 2005 bị bãi bỏ (Đ.292–319: chế tài, trần phạt 8% Đ.301, miễn trách nhiệm Đ.294, thời hiệu 2 năm Đ.319). Sau mốc đó, phạt vi phạm theo Bộ luật Dân sự (Đ.418).
  - Số hiệu luật chưa xác nhận nên kho luật tạm cắt hiệu lực văn bản gốc đến **30/6/2027**.
- **Bộ luật Lao động có luật sửa đổi** (thông qua 21/11/2026, hiệu lực **01/3/2027**; số hiệu chưa xác nhận, kho luật cắt hiệu lực đến **28/02/2027**).
- **Luật Đầu tư 2020 đã bị thay thế** bởi Luật Đầu tư 2025 (143/2025/QH15), hiệu lực 01/3/2026.
- **Luật Xây dựng 2014 đã bị thay thế** bởi Luật Xây dựng 2025 (135/2025/QH15), hiệu lực 01/7/2026; Nghị định 37/2015/NĐ-CP được thay bằng **Nghị định 210/2026/NĐ-CP**.
- **Nghị định 13/2023/NĐ-CP đã hết hiệu lực** từ 01/01/2026, thay bằng Luật Bảo vệ dữ liệu cá nhân (91/2025/QH15) và Nghị định 356/2025/NĐ-CP.

Vì vậy, mọi văn bản luật và mọi quy tắc đều có **khoảng hiệu lực** (`effective_from` / `effective_to`), và agent luôn lọc theo **ngày ký hợp đồng**.

### Nền tảng (áp dụng cho mọi hợp đồng)

| Văn bản | Số hiệu | Tình trạng | Nội dung trọng tâm |
|---|---|---|---|
| Bộ luật Dân sự 2015 | 91/2015/QH13 | Còn hiệu lực, chưa thấy sửa đổi | Giao dịch vô hiệu (Đ.117–133), bất khả kháng (Đ.156), đặt cọc (Đ.328), lãi chậm trả (Đ.357), hợp đồng theo mẫu (Đ.405), phạt vi phạm (Đ.418), thời hiệu khởi kiện (Đ.429), lãi suất vay tối đa 20%/năm (Đ.468) |
| Luật Thương mại 2005 | 36/2005/QH11 | Còn hiệu lực. Chương VII bị bãi bỏ từ 01/01/2028 | Phạt vi phạm tối đa 8% (Đ.301), bồi thường thiệt hại (Đ.302–303), miễn trách nhiệm (Đ.294), thời hiệu 2 năm (Đ.319). Kho luật cắt hiệu lực đến 30/6/2027 do luật sửa đổi chưa xác nhận số hiệu |
| Luật Trọng tài thương mại 2010 | 54/2010/QH12 | Còn hiệu lực (VBHN 60/VBHN-VPQH 2025) | Hiệu lực thỏa thuận trọng tài, điều khoản giải quyết tranh chấp |
| Luật Giao dịch điện tử 2023 | 20/2023/QH15 | Còn hiệu lực (Luật Dữ liệu 60/2024/QH15 sửa một phần) | Hợp đồng điện tử, chữ ký điện tử |

### Theo loại hợp đồng

| Loại hợp đồng | Văn bản | Tình trạng | Điểm cần kiểm tra |
|---|---|---|---|
| Lao động | Bộ luật Lao động 2019 (45/2019/QH14), Nghị định 145/2020/NĐ-CP, Nghị định 293/2025/NĐ-CP (lương tối thiểu vùng từ 01/01/2026) | Còn hiệu lực (luật sửa đổi từ 01/3/2027) | Hành vi cấm như giữ giấy tờ gốc, buộc đặt cọc (Đ.17); loại hợp đồng (Đ.20); thời gian thử việc (Đ.25) và lương thử việc ≥ 85% (Đ.26); đơn phương chấm dứt (Đ.35–36); lương tối thiểu vùng (Vùng I: 5.310.000 đ/tháng) |
| Nhà ở / bất động sản | Luật Nhà ở 2023 (27/2023/QH15), Luật Kinh doanh BĐS 2023 (29/2023/QH15), Luật Đất đai 2024 (31/2024/QH15) | Còn hiệu lực (từ 01/8/2024 theo Luật 43/2024/QH15) | Công chứng/chứng thực; tiền cọc nhà hình thành trong tương lai ≤ 5% giá bán (Đ.23 KDBĐS); lần thanh toán đầu ≤ 30% kể cả tiền cọc (Đ.25 KDBĐS); điều kiện chủ thể và pháp lý dự án |
| Với người tiêu dùng | Luật Bảo vệ quyền lợi người tiêu dùng 2023 (19/2023/QH15) | Còn hiệu lực (sửa từ 01/7/2027) | Điều khoản không có hiệu lực trong hợp đồng theo mẫu / điều kiện giao dịch chung |
| Dữ liệu cá nhân | Luật Bảo vệ dữ liệu cá nhân 2025 (91/2025/QH15), Nghị định 356/2025/NĐ-CP | Hiệu lực từ 01/01/2026 | Sự đồng ý của chủ thể dữ liệu, mục đích xử lý, chuyển dữ liệu ra nước ngoài |
| Sở hữu trí tuệ / phần mềm | Luật Sở hữu trí tuệ 2005 (sửa đổi 2009, 2019, 2022 và 2025 — 131/2025/QH15) | Bản sửa đổi 2025 hiệu lực từ 01/4/2026 | Chuyển nhượng vs. chuyển quyền sử dụng, phạm vi license, quyền nhân thân tác giả, tác phẩm có dùng AI |
| Doanh nghiệp / góp vốn | Luật Doanh nghiệp 2020 (59/2020/QH14, sửa bởi 76/2025/QH15); Luật Đầu tư 2025 (143/2025/QH15) | Còn hiệu lực (LDN sửa đổi 01/7/2025; LĐT 01/3/2026) | Thẩm quyền ký kết, người đại diện theo pháp luật, góp vốn, chuyển nhượng phần vốn, chủ sở hữu hưởng lợi |
| Xây dựng | Luật Xây dựng 2025 (135/2025/QH15), Nghị định 210/2026/NĐ-CP | Hiệu lực 01/7/2026 | Bảo đảm thực hiện hợp đồng, tạm ứng, nghiệm thu, điều chỉnh giá |

---

## 5. Kiến trúc hệ thống & agent

### 5.1. Luồng xử lý khi upload

<p align="center">
  <img src="docs/assets/agent-pipeline.svg" alt="Luồng xử lý bên trong AI Agent B1 đến B5" width="100%" />
</p>

Nguyên tắc thiết kế là **code giữ khung và quyết định cuối, LLM tự quyết bên trong khung**. Agent tự chạy một mạch từ **B1 → B5** mà không dừng lại hỏi giữa chừng:

1. **B1 — Hiểu hợp đồng:** đọc `.docx`/`.pdf`, chuẩn hóa Unicode NFC, tách Điều/Khoản/Điểm, nhận diện loại hợp đồng, các bên, ngày ký, giá trị và vai trò người dùng.
2. **B2 — Lập kế hoạch:** chọn các văn bản luật **còn hiệu lực tại ngày ký** và khoanh vùng điều khoản cần rà soát kỹ.
3. **B3 — Kiểm tra Sai luật (`L1–L5`):** chạy quy tắc cứng YAML (`run_rules`) cho các ngưỡng định lượng (phạt %, lãi suất, thử việc...), kết hợp vòng lặp LLM tra cứu kho luật Hybrid RAG.
4. **B4 — Kiểm tra Bất lợi (`B1–B5`):** đối chiếu `checklists/` để phát hiện điều khoản bị thiếu và phân tích quyền lợi cho **từng bên** trong hợp đồng.
5. **B5 — Tự kiểm chứng (Guardrails):** chạy 6 kiểm tra bằng code + bước phản biện (`b5.critique`), đối chiếu lại nguyên văn từng điều luật qua nhật ký `provenance`. Lỗi "sai luật" thiếu căn cứ sẽ bị hạ xuống Bất lợi hoặc loại bỏ trước khi xuất báo cáo.
6. **Hỏi tiếp (`QA`) / Chạy lại (`rerun`):** người dùng có thể hỏi sâu thêm hoặc sửa giả định (như ngày ký, vai trò) để agent chạy lại phần liên quan.

### 5.2. Bộ công cụ (tools) của agent

Tất cả 8 tool đều khai báo bằng Pydantic v2 và **chỉ đọc**. Trong vòng lặp tool use (`B3`, `B4`, `QA`), LLM chỉ được phép gọi `search_law` và `get_article`:

| Tool | Chức năng | Dùng ở bước |
|---|---|---|
| `read_contract(file)` | Đọc `.docx` / `.pdf` có lớp chữ, chuẩn hóa Unicode NFC (PDF scan tạm trả lỗi rõ) | B1 |
| `segment_clauses(text)` | Tách Điều / Khoản / Điểm, trả về danh sách điều khoản kèm id và vị trí | B1 |
| `extract_metadata(text)` | Trích các bên, ngày ký, giá trị, loại hợp đồng và nhãn chủ đề | B1 |
| `search_law(query, date)` | Tìm điều luật trong kho luật, chỉ trả bản có hiệu lực tại `signed_date` | B3, B4, QA |
| `get_article(law_id, article, date)` | Lấy nguyên văn một điều luật và ghi vào nhật ký `provenance` để B5 kiểm chứng | B3, B4, QA |
| `run_rules(clauses, contract_type, date)` | Chạy quy tắc cứng trong `rules/`, trả về các vi phạm định lượng | B3, B4 |
| `get_checklist(contract_type, party)` | Danh sách điều khoản cần có để bảo vệ từng bên theo loại hợp đồng | B4 |
| `write_report(findings, assumptions)` | Dựng báo cáo chuẩn và xuất Markdown / JSON | B5 |

### 5.3. Nguyên tắc an toàn (guardrails)

Quy tắc nào kiểm được bằng code thì thực thi bằng code; prompt chỉ là lớp phụ:

- **"Sai luật" bắt buộc có căn cứ thật.** Mọi điều luật trong phần Sai luật phải lấy qua `get_article` (có trong `provenance`) và còn hiệu lực tại `signed_date`. Thiếu căn cứ sẽ bị hạ xuống Bất lợi hoặc loại.
- **Không trích dẫn từ trí nhớ.** Trích dẫn hợp đồng không khớp nguyên văn sẽ bị loại ở B5.
- **Quy tắc cứng được ưu tiên.** Với vi phạm định lượng (phạt %, lãi suất, thử việc, tiền cọc), kết quả của `run_rules` quyết định; LLM chỉ giải thích và gợi ý cách sửa.
- **Chống prompt injection.** Nội dung hợp đồng luôn được bọc riêng trong thẻ `<contract_data>` và tách khỏi chỉ dẫn hệ thống; hai tool LLM gọi được đều chỉ đọc.
- **Bảo vệ dữ liệu nhạy cảm.** Log, trace, thông báo lỗi và tóm tắt sự kiện SSE chỉ ghi metadata (id, thời gian, số điều khoản), không chứa nội dung hợp đồng; provider có cờ `trains_on_data: true` bị chặn nhận file upload theo mặc định. Dữ liệu phiên tự xóa sau 7 ngày (`ON DELETE CASCADE`).

### 5.4. Kho luật & tìm kiếm kết hợp (Hybrid RAG)

<p align="center">
  <img src="docs/assets/hybrid-rag.svg" alt="Luồng tra cứu kho luật kết hợp Hybrid RAG" width="100%" />
</p>

- **Nguồn chuẩn:** 18 văn bản luật dạng YAML trong `laws/` được nạp qua pipeline `fetch → parse → validate → review → sync_db` thành **9.398 đoạn** trên PostgreSQL (Neon, 73 MB).
- **Tìm kiếm lai:** chạy song song **BM25** (`syllable_bigram@1`, dựng trong RAM ~0,72s) và **Dense Vector** (Cloudflare Workers AI `@cf/baai/bge-m3` + `pgvector` HNSW `ef_search=60`), gộp bằng **Reciprocal Rank Fusion (`k=60`)** và lọc cứng theo `effective_from / effective_to`. Nếu lỗi mạng hoặc hết quota embedding, hệ thống tự hạ về BM25 để không gián đoạn.

### 5.5. Luồng sự kiện SSE & nối lại không mất dữ liệu

<p align="center">
  <img src="docs/assets/sse-stream.svg" alt="Luồng sự kiện SSE ghi Postgres trước và nối lại bằng after_seq" width="100%" />
</p>

- **Ghi DB trước, đẩy sau:** mọi sự kiện (`step_started`, `tool_call`, `finding`, `finding_retracted`, `run_finished`...) được gắn `seq` tăng dần, ghi vào bảng `run_events` trên PostgreSQL trước rồi mới đẩy qua `Broadcaster` trong bộ nhớ.
- **Không phụ thuộc kết nối trình duyệt:** lượt chạy thực thi dưới dạng `asyncio.Task` nền. Nếu rớt mạng hoặc mở lại tab, Frontend gọi `GET /api/sessions/{id}/runs/{run_id}/events?after_seq=N` để đọc tiếp từ PostgreSQL mà không mất sự kiện nào.

### 5.6. Quy tắc cứng (YAML)

Quy tắc lưu dưới dạng file YAML trong `rules/illegal/` và `rules/unfavorable/`, mỗi quy tắc kèm unit test. Code tự trích số, phần trăm, số tiền, thời hạn kiểu Việt (`vn_numbers.py`) rồi đánh giá biểu thức `condition` bằng AST an toàn (không dùng `eval`).

```yaml
id: TM-301-PENALTY-CAP
category: illegal
group: L1
contract_types: [mua_ban_hang_hoa, dich_vu, thuong_mai]
topics: [phat_vi_pham]
legal_basis:
  - {law: "36/2005/QH11", article: "301"}
effective_from: 2006-01-01
effective_to: 2027-06-30
params: {cap: 8}
facts:
  penalty_rate: {kind: percent, near: ["phạt"], llm_fallback: true}
condition: "penalty_rate.per == 'total' and penalty_rate.value > params.cap"
```

Chi tiết schema quy tắc và checklist: [spec quy tắc](docs/superpowers/specs/2026-12-04-rules-design.md).

### 5.7. Cấu trúc thư mục

```
vietnamese-contract-risk-agent/
├── frontend/            # React 19 + Vite + TypeScript + Tailwind v4 + MSW
├── laws/                # Kho 18 văn bản pháp luật (raw/, parsed/, effective/ YAML)
├── rules/
│   ├── illegal/         # Quy tắc Sai luật (L1–L5), YAML
│   └── unfavorable/     # Quy tắc Bất lợi (B1–B5), YAML
├── checklists/          # Điều khoản cần có theo loại hợp đồng và vai trò
├── migrations/          # Alembic migrations (PostgreSQL + pgvector HNSW)
├── src/
│   ├── agent/           # Vòng lặp agent B1–B5, QA, sự kiện SSE, budget
│   ├── api/             # FastAPI: REST + SSE, middleware log, xử lý lỗi
│   ├── runs/            # RunManager, Broadcaster (chạy agent nền)
│   ├── tools/           # 8 tool thuần (Pydantic): read_contract, search_law, run_rules...
│   ├── retrieval/       # HybridLawStore: BM25 + Cloudflare bge-m3 + pgvector HNSW (RRF)
│   ├── rules_engine/    # Nạp YAML rules/ & checklists/, trích dữ kiện, AST condition
│   ├── llm/             # LLMClient: định tuyến nhiều provider, fallback, rate limit
│   ├── prompts/         # Prompt Markdown + Jinja2 có version & versions.lock
│   ├── guardrails/      # Bọc <contract_data>, kiểm trích dẫn & căn cứ, lọc trace
│   ├── report/          # Schema Finding/Report, dựng và xuất Markdown/JSON
│   ├── storage/         # PostgreSQL (SQLAlchemy 2 async + asyncpg) & InMemoryStore
│   ├── quota/ & jobs/   # Trần lượt chạy, dọn dữ liệu 7 ngày, xử lý run mồ côi
│   └── evals/           # Bộ chạy eval: dataset, khớp nhãn, chỉ số, LLM judge, Langfuse
├── scripts/             # Pipeline nạp luật (fetch/parse/validate/sync_db) & eval
├── evals/               # Bộ câu hỏi retrieval (165 câu) & hợp đồng có đáp án
├── samples/             # Hợp đồng mẫu cho chế độ demo
├── docs/                # Kiến trúc, tech-stack, spec/plan và sơ đồ SVG động
└── tests/               # 1.383 test Python (pytest) + 132 test Frontend (vitest)
```

---

## 6. Lộ trình

> **Tiến độ hiện tại (~80%, cập nhật 2026-12-20):** `pytest`: 1.337 passed (46 skipped khi không đặt `TEST_DATABASE_URL`); `mypy --strict`: sạch 130 file; `ruff`: sạch; frontend `vitest`: 132 passed. Chi tiết xem [`docs/handoff.md`](docs/handoff.md) và [`CLAUDE.md`](CLAUDE.md).

**Giai đoạn 1: Nền tảng**
- [x] Thu thập và chuẩn hóa đủ **18/18 văn bản luật** (9.398 đoạn đồng bộ PostgreSQL/Neon + `pgvector` HNSW), tách theo điều kèm ngày hiệu lực
- [x] Tool đọc hợp đồng: `read_contract`, `segment_clauses`, `extract_metadata` (chuẩn hóa NFC; OCR PDF scan chưa bật)
- [x] Tool tra cứu luật: `search_law`, `get_article` (`HybridLawStore`: BM25 + `bge-m3` + `pgvector` HNSW + RRF)

**Giai đoạn 2: Phát hiện Sai luật**
- [x] Engine quy tắc cứng `YamlRulesEngine` (`rules/illegal/` đợt 1: `TM-301-PENALTY-CAP`) và tool `run_rules`
- [x] Vòng lặp agent B1–B5 tự chạy đến hết, tự kiểm chứng trích dẫn (`provenance` + 6 kiểm tra code + `b5.critique`), đã chạy thử provider thật
- [ ] Bộ eval cho phần Sai luật *(đã xong code runner, scorer, LLM judge, `LangfuseTraceSink` và 12 hợp đồng nháp; còn duyệt nhãn & chốt baseline)*

**Giai đoạn 3: Phát hiện Bất lợi**
- [x] Xác định các bên, gắn từng điểm bất lợi với bên chịu thiệt và ưu tiên hiển thị theo vai trò người dùng
- [ ] Hoàn thiện quy tắc đợt 2 (`rules/unfavorable/` đã có 2 quy tắc đợt 1; phiếu duyệt pháp lý đã lập) và nội dung `checklists/` theo loại hợp đồng
- [ ] Bộ eval cho phần Bất lợi *(chờ duyệt nhãn & chốt baseline)*

**Giai đoạn 4: Sản phẩm**
- [x] Giao diện (`frontend/`: React 19, Vite, Tailwind v4, SSE stream, chạy mock MSW) và Backend (`FastAPI`, PostgreSQL, Alembic, Docker) — đã xong code
- [x] Mở rộng kho luật đủ 18 văn bản (dân sự, thương mại, lao động, nhà ở/BĐS, đất đai, người tiêu dùng, dữ liệu cá nhân, SHTT, doanh nghiệp/đầu tư, xây dựng)
- [ ] Deploy backend & nối frontend với API thật (demo công khai với `samples/`)
- [ ] Xuất báo cáo HTML / PDF *(hiện đã hỗ trợ Markdown và JSON)*

---

## 7. Nguồn văn bản pháp luật

- Cơ sở dữ liệu quốc gia về văn bản pháp luật: https://vbpl.vn
- Cổng thông tin điện tử Chính phủ: https://chinhphu.vn
- Công báo: https://congbao.chinhphu.vn

---

## 8. Cài đặt & chạy thử local

### Yêu cầu
- **Python 3.12+** và [`uv`](https://docs.astral.sh/uv/)
- **Node.js 20+** (cho `frontend/`)
- Tuỳ chọn: PostgreSQL có `pgvector` (hoặc Neon) + khóa API trong `.env` (tham khảo [`.env.example`](.env.example) và [`config/llm.example.yaml`](config/llm.example.yaml))

### 1. Chạy thử Agent qua CLI (không cần API key)

```bash
uv sync
uv run python -m src.agent.cli run tests/fixtures/contracts/mua_ban_gia.txt \
  --text-file --role ben_mua --origin sample \
  --fake-llm tests/fixtures/fake_llm/mua_ban_gia.yaml
```

Để chạy với provider LLM thật và kho luật PostgreSQL: chép `.env.example` → `.env`, `config/llm.example.yaml` → `config/llm.yaml`, điền API key rồi bỏ cờ `--fake-llm` (thêm `--law-store postgres --rules rules`).

### 2. Chạy Backend FastAPI

```bash
# Không đặt DATABASE_URL sẽ tự chạy bằng InMemoryStore
uv run uvicorn src.api.app:app --reload

# Hoặc nối PostgreSQL (Neon / Docker pgvector)
uv run alembic upgrade head
uv run uvicorn src.api.app:app --reload
```

### 3. Chạy Frontend (chế độ mock không cần backend)

```bash
cd frontend
npm install
npm run dev -- --mode mock
```

### 4. Kiểm thử & kiểm tra chất lượng code

```bash
# Backend & Agent
uv run pytest
uv run mypy
uv run ruff check .
uv run python scripts/rules/validate.py
uv run python -m src.evals.cli validate

# Frontend
cd frontend && npm test && npm run build
```

---

## 9. Đóng góp

Chào đón đóng góp, đặc biệt từ người có chuyên môn pháp lý: bổ sung quy tắc, cập nhật văn bản mới, báo lỗi trích dẫn sai.

- Quy tắc **Sai luật** bắt buộc ghi rõ căn cứ pháp lý và khoảng hiệu lực của văn bản.
- Quy tắc **Bất lợi** cần ghi rõ bất lợi cho bên nào và lý do.

---

## Phụ lục A. Kết quả đo retrieval kho luật

Nguồn: `evals/results/retrieval-2026-12-17.json` (149 câu `reviewed` tại thời điểm đo 2026-12-17; ngày 2026-12-19 bộ câu trong `evals/retrieval/queries.yaml` mở rộng lên 165 câu `reviewed` để phủ đủ L3, B2–B5 và 23 câu `cross_doc`; 18/18 văn bản, `@cf/baai/bge-m3`, `syllable_bigram@1`, sau migration HNSW `0003_law_hnsw`). `must_not` vi phạm = 0 ở mọi tổ hợp.

### Theo chế độ (149 câu `reviewed`, tokenizer `syllable_bigram`)

| Chế độ | recall@5 | recall@10 | MRR | must_not | dense ms (mean/p95) |
|---|---|---|---|---|---|
| bm25 | 0.752 | 0.786 | 0.671 | 0 | — |
| dense | 0.897 | 0.959 | 0.816 | 0 | 2428 / 2805 |
| hybrid | 0.903 | 0.945 | 0.814 | 0 | 2384 / 2538 |

Baseline trước HNSW (`evals/results/retrieval-2026-12-16.json`) có recall giống hệt (bm25 0.752/0.786/0.671; dense 0.897/0.959/0.816; hybrid 0.903/0.945/0.814) và dense mean/p95 1822/1802 ms (hybrid 1763/1799 ms). HNSW `ef_search=100` giữ nguyên recall@10; độ trễ đo qua SQLAlchemy/Neon dao động (probe raw `asyncpg` lúc ấm ~240 ms/câu, `ef=60/100` cho recall@10 bằng quét exact).

So sánh bộ tách từ (hybrid recall@10): `syllable_bigram` 0.9448, `underthesea` 0.9448, `pyvi` 0.9379; bm25 lần lượt 0.7862 / 0.7655 / 0.7724 → giữ `syllable_bigram@1`.

### Cập nhật 2026-12-20 (165 câu `reviewed`, `--use-prefer-laws`, sau tối ưu độ trễ Neon/HNSW `ef_search=60`)

Nguồn: `evals/results/retrieval-2026-12-20.json` (bỏ `pool_pre_ping`, gộp `set_config`, `httpx` keep-alive & `prewarm_queries` ở B3). `must_not` vi phạm = 0.

| Chế độ | recall@5 | recall@10 | MRR | must_not | dense ms (mean/p95) |
|---|---|---|---|---|---|
| bm25 | 0.665 | 0.708 | 0.568 | 0 | — |
| dense | 0.832 | 0.888 | 0.719 | 0 | 1743 / 2008 |
| hybrid | 0.832 | 0.932 | 0.747 | 0 | 1649 / 1799 |

### recall@10 theo văn bản (hybrid, `syllable_bigram`, 149 câu)

| Văn bản | Số câu | recall@10 |
|---|---|---|
| 135/2025/QH15 | 7 | 1.000 |
| 143/2025/QH15 | 6 | 0.667 |
| 145/2020/NĐ-CP | 8 | 1.000 |
| 19/2023/QH15 | 5 | 1.000 |
| 20/2023/QH15 | 5 | 1.000 |
| 210/2026/NĐ-CP | 9 | 0.889 |
| 27/2023/QH15 | 6 | 1.000 |
| 29/2023/QH15 | 5 | 1.000 |
| 293/2025/NĐ-CP | 6 | 1.000 |
| 31/2024/QH15 | 6 | 1.000 |
| 356/2025/NĐ-CP | 5 | 1.000 |
| 36/2005/QH11 | 17 | 1.000 |
| 45/2019/QH14 | 20 | 1.000 |
| 50/2005/QH11 | 8 | 1.000 |
| 54/2010/QH12 | 5 | 1.000 |
| 59/2020/QH14 | 5 | 1.000 |
| 91/2015/QH13 | 18 | 0.778 |
| 91/2025/QH15 | 8 | 0.875 |
