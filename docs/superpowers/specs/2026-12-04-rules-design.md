# Thiết kế quy tắc cứng và checklist

Ngày: 2026-12-04
Trạng thái: đã duyệt (2026-12-04). Các mục ở mục 16 vẫn mở.

Spec này chốt H6 (`CLAUDE.md` mục 5.1): định dạng quy tắc trong `rules/`, checklist trong `checklists/`, danh sách mã dùng chung `rules/codes.yaml`, và engine trong `src/rules_engine/` cài `RulesEngine`, `Checklists` mà agent gọi (spec agent §9.3). Mã H1–H13 theo bảng ở `CLAUDE.md` mục 5.1.

Ngoài phạm vi:

- Vòng lặp agent, tool `run_rules`, `get_checklist`, dựng `Finding` từ `RuleHit`: [spec agent](2026-12-03-agent-design.md) mục 7, 9. Spec này nêu các chỗ spec agent phải sửa (mục 13).
- Nguyên văn và hiệu lực điều luật: [spec kho luật](2026-12-04-law-retrieval-design.md). Spec này chỉ đọc `laws/` để kiểm căn cứ của quy tắc.
- Đo chất lượng toàn agent (recall theo nhóm, tỉ lệ bỏ sót của quy tắc): spec Eval. Spec này chỉ chốt test đơn vị cho từng quy tắc.

Các chỗ ghi **(Claude đề xuất)** là quyết định của Claude khi viết spec, chưa được người dùng duyệt riêng. Danh sách ở mục 15. Các chỗ ghi **(cần kiểm)** phải đối chiếu nguồn chính thức (vbpl.vn, chinhphu.vn, congbao.chinhphu.vn) trước khi đưa vào YAML; con số trong spec này chỉ lấy từ README §4, còn lại để trống.

## 1. Mục đích

Quy tắc cứng là chỗ code, không phải LLM, quyết định một điều khoản có vượt ngưỡng hay không. `CLAUDE.md` mục 7: với vi phạm định lượng (phạt %, lãi suất, thời gian thử việc, tiền cọc), kết quả của `run_rules` quyết định; LLM chỉ giải thích và đề xuất cách viết lại. LLM không được tạo finding L1 (spec agent §5).

Với người xem CV, đây là ranh giới đáng khoe nhất của harness: **LLM đọc, code phán**. LLM chỉ giúp tìm đúng con số trong câu chữ khó; mọi con số LLM đưa ra đều được code đọc lại từ nguyên văn trước khi dùng, và phép so ngưỡng luôn nằm trong code, ngưỡng luôn nằm trong YAML có căn cứ.

## 2. Mục tiêu, không làm, phản mục tiêu

**Mục tiêu**

- Định dạng YAML cho quy tắc và checklist, có khoảng hiệu lực, có căn cứ, có test đi kèm từng quy tắc.
- Engine tất định: cùng điều khoản, cùng nhãn chủ đề, cùng dữ kiện thì cùng kết quả; test không cần LLM.
- Đọc được số và phần trăm kiểu Việt (`7,5%`, `5.310.000 đ`, "mười lăm phần trăm", "năm trăm triệu đồng chẵn").
- Khi điều khoản đúng chủ đề mà code không tìm được con số cần tìm, nhờ LLM chỉ ra đoạn chứa nó, rồi code đọc lại và kiểm.
- Bộ quy tắc và checklist đợt 1 cho ba luật đã có trong kho (mục 10, 11).
- Script kiểm tra toàn bộ `rules/` và `checklists/` chạy trong `pytest`.

**Không làm (bản này)**

- Quy tắc cho văn bản chưa có trong kho luật đợt 1: lương tối thiểu vùng (Nghị định 293/2025/NĐ-CP), tiền cọc và thanh toán nhà ở (Luật KDBĐS), người tiêu dùng, dữ liệu cá nhân. Thêm sau khi kho có văn bản đó.
- Quy tắc cần hiểu nghĩa câu để kết luận (đơn phương chấm dứt chỉ trao cho một bên, phạt một chiều, miễn trừ trách nhiệm cho một bên): để vòng lặp LLM ở B4 (spec agent §7.4).
- Quy tắc Bất lợi có ngưỡng không có căn cứ luật (mục 4.2).
- Giao diện soạn quy tắc, sinh quy tắc tự động từ văn bản luật.

**Phản mục tiêu** (chạy được mà vẫn là thất bại)

- Một ngưỡng trong `rules/` không có nguồn, hoặc lấy từ trí nhớ của model.
- Một hit `confidence: high` dựa trên con số code không tự đọc ra từ nguyên văn.
- LLM tự kết luận "vượt ngưỡng", hoặc con số LLM đưa ra được dùng mà không đối chiếu nguyên văn.
- Quy tắc Sai luật trích một điều luật không có trong kho, hoặc hết hiệu lực trong khoảng hiệu lực của quy tắc.
- Một quy tắc không có test dương và test âm.
- Nội dung hợp đồng xuất hiện trong trace, log hay `summary` của sự kiện.

## 3. Ràng buộc

- Interface `RulesEngine`, `Checklists`, `RuleHit`, `ChecklistItem` đã có trong spec agent §9.3 và plan agent Task 8. Spec này **thêm** tham số và trường (mục 7, 13); không đổi nghĩa các trường đã có.
- Nhãn chủ đề `topics: {clause_id: [topic]}` do LLM gắn ở B1 (spec agent §7.1) là đầu vào của engine.
- Engine là code thuần, không gọi LLM, không I/O khi chạy (YAML nạp lúc khởi động). Lời gọi LLM trích dữ kiện do agent thực hiện (mục 7.3).
- Kho luật đợt 1 chỉ có 91/2015/QH13, 36/2005/QH11, 45/2019/QH14 (spec kho luật mục 2). Quy tắc Sai luật đợt 1 chỉ trích ba văn bản này.
  > **Ghi chú (2026-12-04), chưa sửa phạm vi:** spec kho luật đã bỏ chia đợt, kho nạp đủ 18 văn bản README §4. Cần người dùng quyết định: (1) có mở phạm vi quy tắc cho các văn bản ở mục "Không làm" không; (2) `TM-301-PENALTY-CAP` có `effective_to: 2027-12-31` nhưng Đ.301 trong kho chỉ hiệu lực đến 30/6/2027 (spec kho luật §6.3, cắt cả văn bản), tương tự quy tắc `BLLD-*` sau 28/02/2027; (3) `rules/law_priority.yaml` cần mục cho văn bản mới. Chi tiết: spec kho luật §14.
- Chuẩn hóa NFC khi đọc; mở file với `encoding="utf-8"` (`CLAUDE.md` mục 8).
- Quy tắc nằm trong YAML, không viết cứng trong prompt hay code Python (`CLAUDE.md` mục 9).

## 4. Nguyên tắc về ngưỡng (người dùng duyệt 2026-12-04)

### 4.1. Sai luật

Ngưỡng là **quy định bắt buộc** của luật. `legal_basis` bắt buộc, `basis_kind: mandatory`.

### 4.2. Bất lợi

Quy tắc Bất lợi chỉ có ngưỡng khi ngưỡng lấy từ **quy định mặc định của luật**: điều luật cho các bên thỏa thuận khác, và áp một con số khi hợp đồng không thỏa thuận. Hợp đồng kém hơn con số mặc định thì vẫn hợp pháp nhưng bất lợi cho bên mà quy định đó bảo vệ. `legal_basis` là điều luật đó, `basis_kind: default`.

Không có quy định mặc định thì **không làm quy tắc**; việc đánh giá thuộc vòng lặp LLM ở B4, nơi LLM xem được bối cảnh hợp đồng.

Quy tắc Bất lợi không có ngưỡng (so khớp hai giá trị trong chính hợp đồng, danh sách cụm từ) được phép không có `legal_basis`, `basis_kind: none`.

## 5. Cách tiếp cận

| Cách | Đánh đổi |
|---|---|
| A. Chỉ code | Tất định, test hết bằng unit test. Bỏ sót mọi cách viết code không nhận ra; mà LLM bị cấm tạo L1 nên không ai bắt bù |
| B. LLM trích dữ kiện, code so ngưỡng | Recall cao; nhưng kết quả `run_rules` phụ thuộc LLM, mất ranh giới "code quyết định vi phạm định lượng" |
| **C. Lai (người dùng chọn 2026-12-04)** | Code trích trước. Chỉ khi code không tìm được dữ kiện, LLM chỉ ra đoạn chứa nó; code đọc lại con số từ đoạn đó, kiểm nguyên văn, rồi so ngưỡng. Thêm 0–1 lời gọi LLM mỗi lượt; phải sửa spec agent (mục 13) |

## 6. Cấu trúc thư mục

```
rules/
├── codes.yaml              # Mã loại hợp đồng, mã chủ đề điều khoản (nguồn duy nhất)
├── law_priority.yaml       # Thứ tự ưu tiên văn bản theo loại hợp đồng (đã có trong plan agent)
├── illegal/<RULE-ID>.yaml  # Một quy tắc Sai luật một file, kèm test
└── unfavorable/<RULE-ID>.yaml
checklists/<contract_type>.yaml
src/rules_engine/
├── models.py               # Rule, FactSpec, Fact, FactRequest, RuleHit, ChecklistItem
├── loader.py               # Nạp và validate YAML lúc khởi động
├── vn_numbers.py           # Đọc số, tiền, phần trăm, thời hạn kiểu Việt
├── extractors.py           # Trích dữ kiện theo loại (mục 7.2)
├── facts.py                # prepare_facts, accept_llm_facts (mục 7.3)
├── condition.py            # Bộ đánh giá biểu thức an toàn (mục 8.3)
├── engine.py               # YamlRulesEngine
├── checklists.py           # YamlChecklists
└── validate.py             # Kiểm tra toàn bộ rules/ và checklists/ (mục 9)
src/prompts/b3_extract.md   # Prompt trích dữ kiện, có version (spec agent §11)
scripts/rules/validate.py   # Chạy validate.py từ dòng lệnh
tests/rules_engine/         # Test engine, vn_numbers, condition
tests/rules/test_rule_cases.py   # Chạy mọi test khai trong YAML quy tắc
```

Tên file quy tắc trùng `id` **(Claude đề xuất)**. `StubRulesEngine`, `StubChecklists` và fixture của plan agent Task 8 giữ nguyên cho test agent.

## 7. Engine

### 7.1. Luồng một lượt chạy

```
B3 bắt đầu
  │ prepare_facts(clauses, topics, contract_type, on_date)       code
  │   ├─ dữ kiện code trích được (chắc chắn)
  │   └─ FactRequest cho chỗ code không chắc
  │ nếu có FactRequest: LLM b3.extract (1 lời gọi, không tool)    LLM
  │ accept_llm_facts(prep, clauses, answers)                     code
  │   └─ đọc lại con số từ đoạn trích; sai thì loại, ghi trace
  │ run(..., category="illegal", facts)                          code
B4
  │ run(..., category="unfavorable", facts)   dùng lại dữ kiện của B3
```

Chỉ những quy tắc áp dụng cho `contract_type` và có hiệu lực tại `on_date` tham gia (lọc trước khi trích).

### 7.2. Dữ kiện

Mỗi quy tắc khai các dữ kiện nó cần trong `facts:`. Mỗi dữ kiện có một `kind` thuộc danh sách cố định trong code:

| `kind` | Giá trị | Code trích thế nào | LLM giúp được |
|---|---|---|---|
| `percent` | `value: Decimal`, `per: total \| day \| month \| year` | Số kèm `%` hoặc "phần trăm" (số hoặc chữ) trong cửa sổ quanh từ khóa `near` | Có |
| `money` | `amount: int` (đồng) | Số kèm đ, đồng, VNĐ, triệu, tỷ (số hoặc chữ) | Có |
| `duration` | `value: Decimal`, `unit: day \| week \| month \| year`, `working_days: bool` | Số kèm ngày, tuần, tháng, năm; "ngày làm việc" đặt `working_days` | Có |
| `amount_pair` | `digits: int`, `words: int` | Số tiền bằng số, ngay sau là ngoặc "(Bằng chữ: …)" hoặc "(… đồng)" | Không |
| `phrase` | `matched: str` | Khớp danh sách cụm từ, bỏ qua khi có từ phủ định trong cửa sổ trước (`không`, `không được`, `cấm`, `nghiêm cấm`) | Không |

- **Phạm vi:** `scope: clause` (mặc định) trích trong từng điều khoản có nhãn thuộc `topics` của quy tắc; `scope: contract` gom từ mọi điều khoản có nhãn đó (ví dụ lương chính thức nằm ở điều khác lương thử việc).
- **Nhiều ứng viên:** code đánh giá `condition` với **từng** ứng viên; ứng viên đầu tiên (theo vị trí) làm `condition` đúng sinh hit. Ví dụ "phạt 5% nếu giao chậm, 12% nếu giao sai hàng" cho hit trên 12%. Với `scope: contract` có hai dữ kiện, xét mọi cặp, tối đa 25 cặp; vượt thì chỉ xét 25 cặp đầu và ghi trace **(Claude đề xuất)**.
- **Khi nào nhờ LLM:** điều khoản có nhãn thuộc `topics` của quy tắc nhưng code không tìm được ứng viên nào, và dữ kiện có `llm_fallback: true`. Mỗi `FactRequest` gắn với một điều khoản. Không có `llm_fallback` thì coi như không có dữ kiện.
- **Đơn vị của `percent`:** code tìm từ chỉ đơn vị trong cửa sổ sau con số ("mỗi ngày", "/ngày", "một tháng", "/tháng", "một năm", "/năm"). Không có thì lấy `default_per` khai trong YAML (mặc định `total`). `default_per: null` nghĩa là thiếu đơn vị thì không coi là ứng viên; điều khoản đó chuyển sang LLM nếu có `llm_fallback` **(Claude đề xuất)**. Lãi suất (`BLDS-468`) dùng `default_per: null`, vì "lãi suất 1,5%" không ghi kỳ hạn thì không được đoán là theo năm.
- Engine không quy đổi đơn vị. Quy đổi là phép tính trong `condition`, hệ số nằm trong `params` (ví dụ `months_per_year: 12`), để con số quy đổi cũng được duyệt như ngưỡng.
- `vn_numbers.py` đọc: dấu chấm hàng nghìn, dấu phẩy thập phân, khoảng trắng trước `%`, số viết bằng chữ (kể cả "lăm", "mốt", "linh", "lẻ", "chẵn"), "triệu", "tỷ", "gấp đôi", "gấp ba". Mỗi dạng có test (`CLAUDE.md` mục 8).
- Mọi dữ kiện mang vị trí `start`, `end` trong `Clause.text`, để `RuleHit.quote_start/quote_end` trỏ đúng đoạn và B5 kiểm nguyên văn được (spec agent §7.5 kiểm tra 2).

### 7.3. Nhờ LLM trích (`b3.extract`)

- Agent gọi một lần, gom mọi `FactRequest` (tối đa `extract_max_requests`, mặc định 12 **(Claude đề xuất)**). Vượt thì bỏ phần dư, ghi trace.
- Mỗi `FactRequest`: `request_id`, `clause_id`, `kind`, `hint` (câu tiếng Việt từ YAML, ví dụ "mức phạt vi phạm hợp đồng"). Điều khoản bọc trong `<contract_data>` (spec agent §11).
- LLM trả JSON cho từng yêu cầu: `found: bool`, `quote` (đoạn nguyên văn ngắn nhất chứa dữ kiện), giá trị theo `kind`, và với `percent` là `per`.
- **Code kiểm, theo thứ tự; trượt một bước thì loại dữ kiện, ghi trace lý do:**
  1. `quote` là chuỗi con của điều khoản sau cùng phép chuẩn hóa với B5 (NFC, gộp khoảng trắng, thống nhất dấu nháy).
  2. `vn_numbers.py` đọc `quote` ra đúng giá trị LLM đưa (với `percent`, `money`, `duration`). Đọc được nhiều số thì giá trị LLM phải là một trong số đó.
  3. `per` khác `total` thì `quote` phải chứa từ chỉ đơn vị tương ứng ("mỗi ngày", "/ngày", "một tháng", "/năm"...).
- Như vậy LLM chỉ **chỉ ra đoạn nào** và **phân loại** đơn vị; con số luôn do code đọc. Dạng code không đọc được thì không thành dữ kiện, kể cả khi LLM chắc chắn.
- LLM lỗi, hết provider hoặc hết ngân sách: bỏ qua, chỉ dùng dữ kiện code; thêm `facts_partial` vào `incomplete_reasons` (spec agent §13).

### 7.4. Kết quả

`RuleHit` thêm các trường (mục 13):

| Trường | Ý nghĩa |
|---|---|
| `confidence` | `high` nếu mọi dữ kiện do code trích và quy tắc khai `confidence: high`; `medium` nếu có dữ kiện do LLM chỉ ra, hoặc quy tắc khai `medium` |
| `extracted_by` | `code` \| `llm` |
| `basis_kind` | `mandatory` \| `default` \| `none` |
| `measured` | Giá trị đo được, dạng chuỗi hiển thị (`{"penalty_rate": "15%"}`); đã có trong plan |
| `explanation` | Dựng từ mẫu trong YAML với giá trị đo và `params` |

`disadvantaged_role: None` với quy tắc Bất lợi nghĩa là **mọi bên** (thay cho nghĩa "bỏ hit" hiện tại của plan agent Task 13, mục 13). Có mã vai trò mà không bên nào khớp thì vẫn bỏ hit và ghi trace.

Một điều khoản và một quy tắc cho tối đa một hit.

**Quy tắc nhiều dữ kiện:** YAML khai `anchor` là tên dữ kiện quyết định chỗ gắn hit (mặc định dữ kiện đầu tiên trong `facts`). `clause_id`, `quote_start`, `quote_end` lấy từ dữ kiện đó. Vị trí các dữ kiện khác chỉ ghi nhãn điều khoản vào `measured` (`{"official_wage": "Điều 5"}`), không trích nguyên văn. Ví dụ `BLLD-26-PROBATION-WAGE-AMOUNT`: `anchor: probation_wage`, hit gắn vào điều khoản thử việc.

### 7.5. Sự kiện và trace

- Không thêm loại sự kiện, không đổi fixture frontend. Ở B3, agent phát `tool_call` của `run_rules` (`by: "code"`) trước `prepare_facts` và `tool_result` sau `run(category="illegal")`; lời gọi `b3.extract` nằm giữa, chỉ ghi trace như mọi lời gọi LLM khác. Ở B4, `run_rules` là một cặp `tool_call`/`tool_result` bình thường.
- `tool_result` của `run_rules` có `summary` chỉ gồm số liệu: "3 vi phạm · 7 dữ kiện do code đọc · 2 do LLM chỉ ra, 1 bị loại". Đây là chỗ người xem thấy guardrail hoạt động.
- Trace ghi cho mỗi dữ kiện: `rule_id`, `clause_id`, `kind`, `extracted_by`, kết quả kiểm và lý do loại. Không ghi `quote` hay giá trị đọc được (có thể là số tiền trong hợp đồng); chỉ ghi độ dài và mã lý do.

## 8. Định dạng quy tắc

### 8.1. Ví dụ

```yaml
id: TM-301-PENALTY-CAP
category: illegal
group: L1
title: "Mức phạt vượt trần luật định"
contract_types: [mua_ban_hang_hoa, dich_vu, thuong_mai]
topics: [phat_vi_pham]
severity: critical
confidence: high
legal_basis:
  - {law: "36/2005/QH11", article: "301"}
basis_kind: mandatory
effective_from: 2006-01-01
effective_to: 2027-12-31     # Chương VII bị bãi bỏ từ 01/01/2028 (README §4)
params:
  cap: 8
facts:
  penalty_rate:
    kind: percent
    near: ["phạt"]
    hint: "mức phạt vi phạm hợp đồng"
    llm_fallback: true
condition: "penalty_rate.per == 'total' and penalty_rate.value > params.cap"
explanation: "Mức phạt {penalty_rate.value}% vượt trần {params.cap}% giá trị phần nghĩa vụ bị vi phạm."
suggestion: "Giảm mức phạt xuống tối đa {params.cap}% giá trị phần nghĩa vụ bị vi phạm."
tests:
  - text: "Bên vi phạm nghĩa vụ giao hàng phải chịu phạt 15% giá trị hợp đồng."
    topics: [phat_vi_pham]
    expect: {hit: true, measured: {penalty_rate: "15%"}}
  - text: "Bên vi phạm chịu phạt mười lăm phần trăm giá trị phần hàng giao chậm."
    topics: [phat_vi_pham]
    expect: {hit: true}
  - text: "Mức phạt là 7,5% giá trị phần nghĩa vụ bị vi phạm."
    topics: [phat_vi_pham]
    expect: {hit: false}
  - text: "Giá đã bao gồm thuế giá trị gia tăng 10%."
    topics: [thanh_toan]
    expect: {hit: false}
```

### 8.2. Trường

| Trường | Bắt buộc | Ghi chú |
|---|---|---|
| `id` | Có | `[A-Z0-9-]+`, duy nhất, trùng tên file |
| `category`, `group` | Có | `illegal` với L1–L5; `unfavorable` với B1, B3, B4, B5 (B2 thuộc checklist) |
| `title` | Có | Câu ngắn cho UI |
| `contract_types` | Có | Mã trong `codes.yaml`, hoặc `[all]` |
| `topics` | Có | Mã chủ đề trong `codes.yaml`, hoặc `[any]` (quét mọi điều khoản) |
| `severity` | Có | `critical` với `illegal`; `medium`/`low` với `unfavorable` |
| `confidence` | Có | `high` hoặc `medium` (mức cao nhất quy tắc này cho được) |
| `legal_basis` | Theo `basis_kind` | Danh sách `{law, article}`; bắt buộc khi `mandatory` hoặc `default` |
| `basis_kind` | Có | `mandatory` (chỉ `illegal`), `default`, `none` (chỉ `unfavorable`) |
| `effective_from`, `effective_to` | Có / Không | `effective_to` tính cả ngày đó; `null` là chưa có ngày hết |
| `disadvantaged_role` | Không | Chỉ `unfavorable`; bỏ trống là mọi bên |
| `params` | Không | Ngưỡng và hằng số; là chỗ **duy nhất** chứa con số của quy tắc |
| `facts` | Có | Ít nhất một dữ kiện. Mỗi dữ kiện: `kind`, `scope`, `topics` (tùy chọn, ghi đè `topics` của quy tắc cho riêng dữ kiện này), `near`, `window` (số ký tự quanh từ khóa, mặc định 80), `hint`, `llm_fallback`, `default_per` (chỉ `percent`), `phrases` (chỉ `phrase`) |
| `anchor` | Không | Tên dữ kiện quyết định chỗ gắn hit (mục 7.4) |
| `condition` | Có | Biểu thức trên `facts` và `params` (mục 8.3) |
| `explanation`, `suggestion` | Có | Mẫu dùng `{fact.field}` và `{params.x}` |
| `tests` | Có | Ít nhất một `hit: true` và một `hit: false`. Mỗi test là `text` + `topics` (một điều khoản), hoặc `clauses: [{text, topics}]` cho quy tắc `scope: contract`; thêm `contract_type`, `on_date` khi cần |
| `review` | Không | `{reviewed_by, reviewed_at, sources: [url]}`: người dùng điền khi duyệt ngưỡng |

`legal_basis` dạng `{law, article}` thay cho chuỗi tự do trong ví dụ README §5.4, vì `RuleHit.legal_basis` cần cặp để gọi `get_article`. `label` lấy từ `Article.label` lúc chạy.

### 8.3. Biểu thức `condition`

- Cú pháp con của biểu thức Python: so sánh, `and`/`or`, `in`, số, chuỗi, `None`, truy cập thuộc tính `fact.field` và `params.x`, phép `+ - * /`. Không có `not`: phép so trên dữ kiện thiếu cho `False`, nên `not` sẽ lật thành `True` và sinh hit sai; viết phép so ngược lại thay cho `not`.
- `condition.py` phân tích bằng `ast.parse(mode="eval")` và chỉ chấp nhận các node trong danh sách trắng; không bao giờ gọi `eval`/`exec` **(Claude đề xuất)**.
- Tên dữ kiện và tham số được kiểm lúc nạp: tham chiếu tới tên không khai báo thì quy tắc bị từ chối.
- Dữ kiện thiếu: mọi phép so trên dữ kiện thiếu cho `False`; quy tắc không ra hit.

## 9. Kiểm tra (`validate.py`)

Chạy trong `pytest` và bằng `uv run python scripts/rules/validate.py`. Từ chối khi:

1. Schema sai, `id` trùng hoặc khác tên file.
2. Mã loại hợp đồng, mã chủ đề, mã vai trò không có trong `codes.yaml` hoặc `RoleCode`.
3. `basis_kind` không hợp với `category` (mục 8.2); `illegal` không có `legal_basis`.
4. Điều luật trong `legal_basis` không có trong `laws/parsed/`, hoặc khoảng hiệu lực của quy tắc không nằm trong khoảng hiệu lực của điều luật (đọc qua `corpus.py` của spec kho luật mục 6.4). Khi `laws/parsed/` chưa có (kho chưa nạp), bước này báo **cảnh báo** thay vì lỗi; cờ `--strict` biến cảnh báo thành lỗi, dùng trước khi deploy.
5. `condition` hoặc mẫu `explanation`/`suggestion` tham chiếu tên không khai báo.
6. Thiếu test dương hoặc test âm.
7. Con số xuất hiện trong `condition`, `explanation`, `suggestion` mà không qua `params` (chống viết cứng ngưỡng) **(Claude đề xuất)**.
8. Quy tắc có `params` mà thiếu `review.sources` khi chạy `--strict`.

`tests/rules/test_rule_cases.py` chạy mọi mục `tests:` của mọi quy tắc qua `YamlRulesEngine` với dữ kiện chỉ do code trích. Test cho nhánh LLM dùng `FakeLLM` của plan agent.

## 10. Quy tắc đợt 1

Con số ghi **(cần kiểm)** chưa có trong README §4: tra trên vbpl.vn, ghi URL vào `review.sources`, người dùng duyệt trước khi quy tắc vào `rules/`. Việc tra này là bước đầu của plan, trước khi viết YAML.

| `id` | Nhóm | Căn cứ | Điều kiện | Ghi chú |
|---|---|---|---|---|
| `TM-301-PENALTY-CAP` | L1 | Đ.301, 36/2005/QH11 | Phạt `per: total` > 8% | 8% và hiệu lực đến 31/12/2027 theo README §4 |
| `BLDS-468-INTEREST-CAP` | L1 | Đ.468, 91/2015/QH13 | Lãi suất quy về năm > 20% | 20%/năm theo README §4. Chỉ `vay`. `default_per: null`. Hệ số quy đổi tháng sang năm (`params`) và ngoại lệ khi luật khác quy định **(cần kiểm)** |
| `BLLD-26-PROBATION-WAGE-PCT` | L1 | Đ.26, 45/2019/QH14 | Lương thử việc ghi bằng phần trăm < 85% | 85% theo README §4 |
| `BLLD-26-PROBATION-WAGE-AMOUNT` | L1 | Đ.26, 45/2019/QH14 | Lương thử việc / lương công việc < 85%, hai số tiền (`scope: contract`, `anchor: probation_wage`) | `confidence: medium`, vì ghép hai số tiền từ hai điều khoản dễ ghép nhầm |
| `BLLD-25-PROBATION-DURATION` | L1 | Đ.25, 45/2019/QH14 | Thời gian thử việc > mức tối đa cao nhất của mọi loại công việc | Con số **(cần kiểm)**. Chỉ bắt trường hợp chắc chắn vượt; vượt mức của từng loại công việc cụ thể chưa bắt được (mục 14) |
| `BLLD-17-DOCS-DEPOSIT` | L2 | Đ.17, 45/2019/QH14 | Cụm từ giữ bản chính giấy tờ, buộc đặt cọc, không có phủ định đứng trước | `confidence: medium`. Câu chữ của Đ.17 **(cần kiểm)** |
| `TM-318-SHORT-CLAIM-PERIOD` | B5 | Đ.318, 36/2005/QH11 | Thời hạn khiếu nại < thời hạn mặc định | Con số, và việc Đ.318 là quy định mặc định, **(cần kiểm)**. Chương VII nên hiệu lực đến 31/12/2027. `disadvantaged_role: ben_mua` |
| `GEN-AMOUNT-WORDS-MISMATCH` | B4 | | `amount_pair.digits != amount_pair.words` | `topics: [any]`, mọi bên chịu thiệt, `severity: medium`, `confidence: high` |
| `GEN-VAGUE-TERMS` | B3 | | Có cụm từ trong danh sách | `topics: [any]`, mọi bên, `severity: low`, `confidence: medium`. Danh sách cụm từ người dùng duyệt; bản nháp từ README §2.2 |

`GEN-SHORT-NOTICE` bị bỏ khỏi đợt 1 theo mục 4.2 (chưa thấy quy định mặc định về số ngày báo trước cho mua bán, dịch vụ).

## 11. Checklist

### 11.1. Định dạng

```yaml
contract_type: mua_ban_hang_hoa
items:
  - topic: bao_hanh
    roles: [ben_mua]
    title: "Bảo hành"
    severity: low
    why: "<khi thiếu điều khoản này thì điều gì xảy ra với bên này>"
    suggestion: "..."
    legal_basis: []            # tùy chọn, {law, article}
    effective_from: 2006-01-01
    effective_to: null
```

- `Checklists.get(contract_type, role_code, on_date)` trả các mục có `role_code` trong `roles` và còn hiệu lực tại `on_date`. Loại hợp đồng không có file thì trả rỗng.
- `topic` phải có trong `codes.yaml`. `validate.py` kiểm như mục 9 (mã, hiệu lực, căn cứ nếu có).
- Cách agent dùng checklist giữ nguyên spec agent §7.4: chủ đề không có điều khoản nào mang nhãn thì thành finding B2, `source: checklist`.

### 11.2. Nội dung đợt 1

Ba file: `mua_ban_hang_hoa`, `dich_vu`, `lao_dong`, mỗi file cho cả hai vai trò của loại đó. Chủ đề lấy từ README §2.2 nhóm B2: bất khả kháng, giải quyết tranh chấp, luật áp dụng, bảo mật, bảo hành, thời hạn thanh toán, nghiệm thu. Nội dung từng mục (`why`, `severity`, bên nào cần) là quyết định pháp lý: Claude soạn nháp, người dùng duyệt trước khi commit.

## 12. Mã dùng chung `rules/codes.yaml`

- Nguồn duy nhất cho `contract_types` và `clause_topics` (spec agent §7.1, plan agent Task 1). Agent, quy tắc, checklist, frontend (qua nhãn trong sự kiện `metadata`) đều đọc từ đây.
- Giữ nguyên danh sách ban đầu của plan agent Task 1, chỉ thêm chủ đề `khieu_nai` (Khiếu nại) cho `TM-318-SHORT-CLAIM-PERIOD` **(Claude đề xuất)**. `BLLD-17-DOCS-DEPOSIT` dùng `topics: [any]` vì cụm từ có thể nằm ở bất kỳ điều nào của hợp đồng lao động.
- Mã vai trò giữ ở `RoleCode` trong `src/domain/` (plan agent Task 2), không chép sang YAML.
- Thêm mã mới: sửa `codes.yaml` và prompt B1 nhận danh sách mới từ file này (không viết cứng trong prompt).

## 13. Thay đổi với spec và plan khác

Sửa trong cùng thay đổi khi spec này được duyệt:

**Spec agent**

- §7.3 bước 1 tách thành: `prepare_facts` → `b3.extract` nếu có `FactRequest` → `accept_llm_facts` → `run(category="illegal", facts)`. Dữ kiện lưu trong `ctx` cho B4.
- §7.4 bước 2: `run(category="unfavorable", facts)`; `disadvantaged_role: None` nghĩa là mọi bên.
- §8 `rerun`: dữ kiện tính lại (loại hợp đồng hoặc ngày ký có thể đổi tập quy tắc).
- §9.3 `RulesEngine`:

```python
class RulesEngine(Protocol):
    def prepare_facts(self, clauses: list[Clause], topics: dict[str, list[str]],
                      contract_type: str, on_date: date) -> FactPrep: ...
    def accept_llm_facts(self, prep: FactPrep, clauses: list[Clause],
                         answers: list[FactAnswer]) -> FactSet: ...
    async def run(self, clauses: list[Clause], topics: dict[str, list[str]],
                  contract_type: str, on_date: date,
                  category: Literal["illegal", "unfavorable"],
                  facts: FactSet) -> list[RuleHit]: ...
```

- §10: thêm `purpose` `b3.extract` (JSON, không tool).
- §11: thêm prompt `b3_extract`.
- §13 bảng độ tin cậy: dòng `rule` thành "`high`, hoặc `medium` khi quy tắc khai `medium` hay có dữ kiện do LLM chỉ ra". Thêm mã `facts_partial` vào `incomplete_reasons`.
- §14: thêm `extract_max_requests` (12).

**Plan agent**

- Task 1: `codes.yaml` thêm `khieu_nai`; ghi chú spec Quy tắc sở hữu file.
- Task 8: `RuleHit` thêm `confidence`, `extracted_by`, `basis_kind`, `explanation`; `StubRulesEngine` cài thêm `prepare_facts` (trả rỗng) và `accept_llm_facts`.
- Task B3, B4: dựng `Finding` với `confidence=hit.confidence`, `explanation=hit.explanation`; `disadvantaged_role is None` cho mọi bên.

**Khác**

- README §5.4: thay hai ví dụ YAML bằng ví dụ mục 8.1 và trỏ tới spec này.
- `CLAUDE.md` mục 2, 5.1, H6; `docs/architecture.md`, `docs/tech-stack.md`.

### 13.1. Thứ tự triển khai và điểm dừng chờ người dùng

Plan Quy tắc chạy sau plan agent Task 8 (Protocol và `StubRulesEngine`) và sau các task B3, B4 của plan agent. Phần nối vào agent (gọi `prepare_facts`, `b3.extract`, `accept_llm_facts`; prompt `b3_extract`; dựng `Finding` từ trường mới) là các task trong plan Quy tắc, sửa code agent đã có **(Claude đề xuất)**.

Thứ tự:

1. Engine, `vn_numbers`, `condition`, `validate`, checklist loader: không phụ thuộc quyết định pháp lý.
2. Quy tắc không phụ thuộc mục cần kiểm: `TM-301-PENALTY-CAP` (ngưỡng và ngày hiệu lực có trong README §4 và spec kho luật §6.1) và hai quy tắc `GEN-*`. Hai quy tắc `BLLD-26-*` và `BLDS-468-INTEREST-CAP` có ngưỡng trong README nhưng còn chờ ngày hiệu lực của 45/2019/QH14 và 91/2015/QH13 (spec kho luật §6.1 ghi "cần kiểm"), nên chuyển sang bước 4.
3. Nối vào agent.
4. **Dừng chờ người dùng:** agent lập trình tra vbpl.vn cho các mục **(cần kiểm)**, ghi số liệu kèm URL vào một phiếu duyệt trong `docs/`, người dùng duyệt (`CLAUDE.md` mục 12). Phiếu gồm cả ngày hiệu lực của 45/2019/QH14 và 91/2015/QH13. Duyệt xong mới viết `BLLD-26-*`, `BLDS-468-INTEREST-CAP`, `BLLD-25-PROBATION-DURATION`, `BLLD-17-DOCS-DEPOSIT`, `TM-318-SHORT-CLAIM-PERIOD`, danh sách cụm từ `GEN-VAGUE-TERMS` bản chính thức và nội dung checklist.

## 14. Giới hạn đã biết

- Quy tắc bỏ sót thì không ai bắt bù, vì LLM không được tạo L1. Vòng lặp B3 có thể đề xuất L1; code bỏ và ghi trace (spec agent §7.3). Spec Eval đếm các đề xuất này, gắn với nhãn L1 cùng vị trí, để tìm chỗ quy tắc còn thủng ([spec eval](2026-12-04-eval-design.md) mục 7.3).
- Nhãn chủ đề do LLM gắn ở B1: gắn sai thì quy tắc sót hoặc chạy nhầm. Quy tắc quan trọng có thể dùng `topics: [any]` kèm `near` chặt hơn; chọn bằng eval.
- Chưa xử lý: phạt theo ngày không giới hạn tổng (`per: day`), phạt bằng số tiền tuyệt đối (cần giá trị phần nghĩa vụ bị vi phạm), thử việc vượt mức của từng loại công việc. Cả ba cần quyết định pháp lý trước khi làm (mục 16).
- `phrase` chỉ chặn phủ định đứng ngay trước trong cửa sổ cố định; câu phủ định phức tạp vẫn có thể báo nhầm. Vì vậy quy tắc `phrase` tối đa `confidence: medium`.

## 15. Quyết định của Claude cần người dùng xem

1. Tên file quy tắc trùng `id`, một quy tắc một file, test nằm trong cùng file (mục 6, 8).
2. `condition` dùng cú pháp con của Python phân tích bằng `ast`, danh sách trắng node (mục 8.3).
3. `extract_max_requests = 12` (mục 7.3).
4. `validate.py` từ chối con số viết ngoài `params` (mục 9, bước 7).
5. Chỉ thêm chủ đề `khieu_nai` (mục 12).
6. Quy tắc `phrase` tối đa `confidence: medium` (mục 14).
7. Nhiều ứng viên trong một điều khoản: code xét từng ứng viên, ứng viên đầu tiên vi phạm sinh hit; LLM chỉ được nhờ khi code không tìm được ứng viên nào; giới hạn 25 cặp với hai dữ kiện (mục 7.2).
8. Đơn vị của phần trăm: thiếu từ chỉ đơn vị thì lấy `default_per`; lãi suất đặt `default_per: null` để không đoán kỳ hạn (mục 7.2).
9. Quy tắc nhiều dữ kiện gắn hit theo `anchor` (mục 7.4).
10. Không thêm loại sự kiện; `b3.extract` nằm trong cặp `tool_call`/`tool_result` của `run_rules` ở B3 (mục 7.5).
11. Phần nối vào agent thuộc plan Quy tắc, chạy sau plan agent; mục **(cần kiểm)** do agent lập trình tra và người dùng duyệt qua phiếu (mục 13.1).

## 16. Còn mở

- Mọi mục **(cần kiểm)** ở mục 10: con số của Đ.25 BLLĐ và Đ.318 Luật Thương mại; câu chữ Đ.17 BLLĐ; quy đổi lãi suất và ngoại lệ của Đ.468 BLDS.
- Điều khoản chuyển tiếp của luật sửa đổi Luật Thương mại: trần 8% áp theo ngày ký hay ngày vi phạm (README §4). Quy tắc hiện chọn theo `signed_date`, như mọi quy tắc khác.
- Phạt theo ngày, phạt bằng số tiền tuyệt đối, thử việc theo loại công việc (mục 14).
- Danh sách cụm từ của `GEN-VAGUE-TERMS`; nội dung checklist (mục 11.2).
