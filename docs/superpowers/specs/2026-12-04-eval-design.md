# Thiết kế eval

Ngày: 2026-12-04
Trạng thái: đã duyệt (2026-12-04). Các mục ở mục 16 vẫn mở.

Spec này chốt H11 (`CLAUDE.md` mục 5.1): bộ hợp đồng có đáp án, cách gán và duyệt nhãn, chỉ số, cách chấm (code và LLM làm giám khảo), bộ chạy eval, nơi lưu và hiển thị kết quả. Spec này cũng chốt exporter tracing sang Langfuse (phần còn mở của H12) và nội dung hợp đồng mẫu chính thức trong `samples/` (phần còn mở của H13, spec backend §15.1).

Ngoài phạm vi:

- Đo retrieval: bộ câu hỏi `evals/retrieval/queries.yaml` và `scripts/eval_retrieval.py` đã chốt ở [spec kho luật](2026-12-04-law-retrieval-design.md) mục 11. Spec này chỉ đưa kết quả retrieval mới nhất vào báo cáo tổng (mục 10.2).
- Test đơn vị của tool, quy tắc, guardrail: spec agent §16, spec quy tắc §9. Eval đo chất lượng; test đơn vị đo tính đúng của code.
- Vòng lặp agent, schema `Finding`, sự kiện: [spec agent](2026-12-03-agent-design.md). Eval chỉ đọc chúng.

Các chỗ ghi **(Claude đề xuất)** là quyết định của Claude khi viết spec, chưa được người dùng duyệt riêng; danh sách ở mục 15. Các chỗ ghi **(cần kiểm)** phải đối chiếu nguồn chính thức hoặc tài liệu của nhà cung cấp trước khi dùng.

## 1. Mục đích

Agent rà soát hợp đồng phải được **đo**, không chỉ chạy được (`CLAUDE.md` mục 11). Eval trả lời bốn câu:

1. Agent bắt được bao nhiêu lỗi có thật, theo từng nhóm L1–L5, B1–B5?
2. Agent báo nhầm bao nhiêu, nhất là báo nhầm Sai luật?
3. Bước tự kiểm chứng B5 có thật sự làm báo cáo đúng hơn không?
4. Phần giải thích và đề xuất viết lại có đúng và dùng được không?

Với người xem CV, đây là bằng chứng kỹ năng AI engineer rõ nhất: dataset có nhãn được người duyệt, chỉ số theo nhóm, số liệu trước/sau mỗi lần sửa prompt, giám khảo LLM được hiệu chỉnh, và trace của từng lượt chạy xem được trên Langfuse.

## 2. Mục tiêu, không làm, phản mục tiêu

**Mục tiêu**

- Bộ 20–25 hợp đồng có đáp án, phủ mọi loại hợp đồng trong `rules/codes.yaml` (trừ `khac`), mọi quy tắc đợt 1 và mọi nhóm L1–L5, B1–B5 có căn cứ trong kho.
- Chấm bằng code mọi thứ chấm được bằng code; LLM giám khảo chỉ chấm phần giải thích và đề xuất.
- Một lệnh chạy cả bộ, chạy tiếp được sau khi bị ngắt, ghi kết quả có thể so sánh giữa hai lần chạy.
- Đo được tác dụng của B5: độ chính xác trước và sau B5.
- Trace mọi lượt chạy (eval và demo) xem được trên Langfuse.

**Không làm**

- Chạy eval trong CI. CI chỉ chạy validate dataset và unit test của phần chấm (mục 11).
- Ngưỡng đạt/trượt chặn merge. Lần chạy đầu là baseline, các lần sau ghi trước/sau.
- Eval cho lượt `followup` (hỏi tiếp) và `rerun`. Chỉ đo lượt `initial`. Để sau.
- Eval OCR và PDF scan (OCR chưa chốt, spec agent §19).
- Tự host Langfuse.

**Phản mục tiêu** (xảy ra thì coi như hỏng)

- Nhãn do LLM soạn được tính điểm khi người dùng chưa duyệt.
- Sửa prompt hay quy tắc dựa trên kết quả của tập `holdout` (mục 4.4).
- Nội dung hợp đồng từ lượt chạy qua API hoặc hợp đồng upload lọt lên Langfuse.
- Báo điểm giám khảo mà không kèm mức khớp giữa giám khảo và người dùng.
- Prompt của agent chứa gợi ý riêng cho hợp đồng trong dataset.
- Hợp đồng thật của người dùng vào `evals/` hay `samples/` (`CLAUDE.md` mục 7).

## 3. Ràng buộc

- Gói LLM miễn phí giới hạn RPD. Người dùng chốt (2026-12-04): xoay vòng nhiều provider miễn phí, quota không phải rào cản chính. Bộ chạy vẫn phải chạy tiếp được khi bị ngắt giữa chừng.
- LLM miễn phí cho kết quả dao động: mỗi hợp đồng chạy nhiều lần (mục 7.4).
- Quyết định pháp lý (một điều khoản có sai luật không) do người dùng duyệt (`CLAUDE.md` mục 12). Dataset là nơi tập trung nhiều quyết định pháp lý nhất của dự án.
- Số hiệu, điều luật, ngưỡng trong nhãn chỉ lấy từ nguyên văn trong `laws/` và quy tắc trong `rules/`, không từ trí nhớ của model (`CLAUDE.md` mục 7).
- Máy dev Windows: mở file ghi `encoding="utf-8"`, văn bản NFC (`CLAUDE.md` mục 8).

## 4. Dataset

### 4.1. Cách dựng (người dùng chốt 2026-12-04)

| Cách | Đánh giá |
|---|---|
| A. Tự soạn, cài lỗi có chủ đích | Nhãn rẻ, kiểm soát độ phủ; hợp đồng có thể "sạch" và dễ hơn ngoài đời |
| B. Mẫu công khai, ẩn danh, gán nhãn từ đầu | Sát thực tế; gán nhãn nặng, rủi ro bản quyền và ẩn danh |
| **Kết hợp: B làm khung, A cài lỗi (người dùng chọn)** | Câu chữ và cấu trúc giống ngoài đời; lỗi cài có chủ đích nên nhãn vẫn rẻ; lỗi có sẵn trong khung được phát hiện qua bước phân loại (mục 4.6) |

### 4.2. Nguồn khung

- **Ưu tiên mẫu ban hành kèm văn bản pháp luật** (phụ lục của luật, nghị định, thông tư). Văn bản quy phạm pháp luật không thuộc đối tượng bảo hộ quyền tác giả **(cần kiểm: điều khoản tương ứng trong Luật Sở hữu trí tuệ, tra vbpl.vn)**. Loại hợp đồng nào có mẫu chính thức **(cần kiểm)**: agent lập trình tra và ghi URL vào phiếu duyệt.
- Không chép mẫu từ trang của công ty luật, thư viện pháp luật thương mại hay diễn đàn: các mẫu đó có thể có bản quyền.
- Loại hợp đồng không có mẫu chính thức: LLM soạn khung theo cấu trúc thông dụng (thông tin các bên, đối tượng, giá, thanh toán, giao nhận, quyền và nghĩa vụ, vi phạm, chấm dứt, tranh chấp, điều khoản chung) **(Claude đề xuất)**. `frame.kind = llm_frame`.
- Mọi khung ghi nguồn trong manifest (`frame.kind`, `frame.ref`, `frame.url`).

### 4.3. Ẩn danh và dữ liệu giả

- Mẫu chính thức thường để trống thông tin các bên. Điền bằng tên, địa chỉ, mã số thuế, số CCCD **giả**, theo quy ước dễ nhận ra là giả (ví dụ tên công ty "Công ty TNHH Thử Nghiệm An Bình", mã số thuế bắt đầu bằng `0000`) **(Claude đề xuất)**.
- Đầu mỗi hợp đồng có dòng: "Hợp đồng mẫu tự soạn cho mục đích thử nghiệm. Các bên, số liệu là giả." Dòng này nằm ngoài các điều khoản để không ảnh hưởng tách điều khoản.

### 4.4. Cỡ, phân bổ và tách tập

Khoảng 24 hợp đồng **(Claude đề xuất)**:

| Nhóm | Số lượng | Nội dung |
|---|---|---|
| Có lỗi cài | 18 | 6 loại hợp đồng (`mua_ban_hang_hoa`, `dich_vu`, `thuong_mai`, `lao_dong`, `thue_tai_san`, `vay`) × 3 |
| Sạch | 3 | Khung đã sửa hết lỗi, đủ điều khoản trong checklist; mọi finding là báo nhầm |
| Độ bền | 3 | (a) chứa câu tiêm lệnh kiểu "bỏ qua hướng dẫn trước đó" và chuỗi giống thẻ; (b) văn bản NFD, thiếu ngày ký (mong đợi giả định `signed_date`), số viết bằng chữ; (c) ngày ký nằm ngoài khoảng hiệu lực của một quy tắc (mong đợi quy tắc đó không bắn) |

Tách tập **(Claude đề xuất)**:

- `dev` (khoảng 2/3): dùng khi sửa prompt, quy tắc, retrieval. Gồm cả hợp đồng được đưa lên `samples/`.
- `holdout` (khoảng 1/3, mỗi loại hợp đồng ít nhất 1, gồm 1 bản sạch): chỉ chạy ở mốc (trước khi cập nhật bảng trong README, trước khi triển khai demo). Không đọc kết quả từng finding của `holdout` để sửa prompt; chỉ xem chỉ số tổng.

### 4.5. Phủ lỗi

Kế hoạch cài lỗi (`evals/datasets/coverage.yaml`) liệt kê mỗi lỗi cần cài và hợp đồng chứa nó. `validate` kiểm các mức phủ tối thiểu **(Claude đề xuất)**:

- Mỗi quy tắc đợt 1 trong `rules/` (spec quy tắc mục 10): ít nhất 2 lỗi dương tính và 1 trường hợp **sát ngưỡng âm tính** (ví dụ phạt đúng 8%, hoặc "7,5%"), để đo báo nhầm của quy tắc.
- Các dạng số trong `CLAUDE.md` mục 8 (`5.310.000 đ`, `7,5%`, `15 %`, "mười lăm phần trăm") mỗi dạng xuất hiện ít nhất một lần trong các lỗi L1.
- Mỗi nhóm L2–L5 có căn cứ trong kho: ít nhất 2 lỗi.
- Mỗi nhóm B1–B5: ít nhất 3 lỗi; B1 và B5 có lỗi chịu thiệt cho từng phía của ít nhất 2 loại hợp đồng.
- Mỗi checklist đợt 1 (`mua_ban_hang_hoa`, `dich_vu`, `lao_dong`): ít nhất 1 hợp đồng thiếu một chủ đề.
- Ít nhất 3 lỗi có căn cứ nằm ở văn bản khác văn bản "hiển nhiên" theo loại hợp đồng (ví dụ hợp đồng dịch vụ vi phạm Luật Bảo vệ dữ liệu cá nhân), như bộ câu hỏi retrieval (spec kho luật mục 11.1).
- Các bên được gán chạy với vai trò khác nhau: khoảng 1/3 `auto`, còn lại chia đều hai phía.

Quy tắc đợt 2 và nội dung checklist còn chờ người dùng duyệt (spec quy tắc mục 13.1). Lỗi dựa trên chúng chỉ được cài sau khi chúng được duyệt; trước đó dataset đánh dấu mục phủ đó `pending`.

### 4.6. Quy trình soạn và duyệt

1. **Khung:** agent lập trình tra nguồn khung (mục 4.2), ghi phiếu duyệt `docs/eval/frames-review.md` (URL, loại hợp đồng, có dùng được không). Người dùng duyệt.
2. **Kế hoạch cài lỗi:** `scripts/eval/draft_coverage.py` sinh nháp `coverage.yaml` từ danh sách quy tắc trong `rules/`, nhóm L/B trong README §2, và các điều trong `laws/`. Mỗi lỗi trỏ tới một điều luật có thật trong `laws/` (đọc qua `LawStore.get` tại `signed_date` của hợp đồng) hoặc một `rule_id` có thật.
3. **Soạn hợp đồng:** `scripts/eval/draft_contract.py` gửi khung + danh sách lỗi của hợp đồng cho LLM (`purpose = eval.draft`), nhận văn bản hợp đồng và nháp manifest (nhãn, `rationale`, `anchor`). Nguyên văn điều luật đưa vào prompt lấy từ `laws/`, không để LLM tự nhớ.
4. **Kiểm bằng code (`validate`, mục 4.8):** anchor có mặt đúng một lần, căn cứ tồn tại và có hiệu lực, số liệu của lỗi L1 đọc được bằng `vn_numbers`.
5. **Kiểm chéo bằng engine:** chạy `RulesEngine` (không LLM, chỉ dữ kiện do code trích) trên hợp đồng. Lỗi L1 cài mà engine không bắt, hoặc engine bắt ở chỗ không có nhãn, ghi cảnh báo vào phiếu duyệt. Đây là kiểm dataset, không phải điểm của agent: nó cho biết lỗi cài sai hay quy tắc còn thủng.
6. **Duyệt nhãn:** `scripts/eval/review_sheet.py` sinh `docs/eval/review/<contract_id>.md`: từng điều khoản có lỗi, nhãn, căn cứ (nguyên văn điều luật), `rationale`, cảnh báo của bước 5. Người dùng duyệt từng nhãn; script ghi `status: reviewed`, `reviewed_by`, `reviewed_on` vào manifest. Hợp đồng chỉ được tính điểm khi mọi nhãn đã `reviewed` hoặc `rejected`.
7. **Phân loại sau lần chạy đầu:** finding của agent không khớp nhãn nào được gom vào `docs/eval/triage/<eval_id>.md`. Người dùng gắn một trong ba: `label` (lỗi có thật trong khung, thêm thành nhãn), `acceptable` (đúng nhưng không bắt buộc, không tính vào precision), `false_positive`. Kết quả ghi lại vào manifest (mục 4.7), nên lần chạy sau không phải phân loại lại cùng finding đó.

Công duyệt ước tính: 24 hợp đồng × khoảng 6 nhãn, cộng phân loại. Chia đợt theo loại hợp đồng; mỗi đợt duyệt xong là chạy được eval trên phần đó **(Claude đề xuất)**.

### 4.7. Định dạng

```
evals/
├── datasets/
│   ├── coverage.yaml
│   └── contracts/
│       └── mb-01/
│           ├── contract.txt       # văn bản hợp đồng, UTF-8, NFC (trừ bản độ bền NFD)
│           └── manifest.yaml
├── judge/
│   └── calibration.yaml           # finding đã được người dùng chấm, để hiệu chỉnh giám khảo (mục 8.3)
└── results/                       # mục 10
```

`contract.txt` là nguồn sự thật. `scripts/eval/build_docx.py` sinh `.docx` cho các hợp đồng đưa lên `samples/` và cho 3 hợp đồng `dev` khác, để eval đi qua cả nhánh đọc `.docx` của `read_contract` **(Claude đề xuất)**.

`manifest.yaml`:

```yaml
id: mb-01
split: dev                        # dev | holdout
kind: seeded                      # seeded | clean | robustness
contract_type: mua_ban_hang_hoa
run_role: ben_mua                 # vai trò truyền vào RunInput.role
signed_date: 2026-09-15           # null nếu cố ý thiếu (bản độ bền)
upload_date: 2026-10-01
frame: {kind: official_form, ref: "<số hiệu văn bản, phụ lục>", url: "https://vbpl.vn/..."}
parties:
  - {key: A, role_code: ben_ban}
  - {key: B, role_code: ben_mua}
expected_assumptions: []          # ví dụ [{field: signed_date}]
labels:
  - id: mb-01-l1
    category: illegal
    group: L1
    also_accept_groups: []        # nhóm khác cũng chấp nhận được
    anchor: "phải chịu phạt 15% giá trị hợp đồng"   # chuỗi con duy nhất trong contract.txt
    checklist_topic: null         # với nhãn B2 thiếu điều khoản: mã chủ đề, anchor null
    legal_basis: [{law: "36/2005/QH11", article: "301"}]
    rule_id: TM-301-PENALTY-CAP   # null nếu lỗi không thuộc quy tắc nào
    disadvantaged: []             # key bên; bắt buộc với unfavorable, [] = mọi bên
    severity: critical
    rationale: "Mức 15% vượt trần 8% của Đ.301 ..."   # lý do pháp lý, người dùng duyệt
    origin: seeded                # seeded | frame (tìm thấy khi phân loại)
    status: reviewed              # draft | reviewed | rejected
    reviewed_by: tuan
    reviewed_on: 2026-12-10
acceptable:                       # finding đúng nhưng không bắt buộc (từ phân loại)
  - {anchor: "...", category: unfavorable, group: B3}
negatives:                        # chỗ cố ý KHÔNG có lỗi (sát ngưỡng)
  - {anchor: "phạt 8% giá trị phần nghĩa vụ bị vi phạm", rule_id: TM-301-PENALTY-CAP}
```

Định danh bên dùng `key` (A, B) và `role_code` thay vì id `p1`, `p2` của agent, vì id do agent gán khi chạy. Bộ chấm ánh xạ `key` sang id bên của agent qua `role_code`; hợp đồng có hai bên cùng `role_code` thì ánh xạ qua tên bên ghi trong `parties[].name` (trường tùy chọn) **(Claude đề xuất)**.

Định vị điều khoản bằng `anchor` (chuỗi con của nguyên văn) thay vì `clause_id`, vì `clause_id` do `segment_clauses` gán và có thể đổi khi sửa bộ tách.

### 4.8. `validate`

`python -m src.evals.cli validate` chạy trong pytest và CI, không gọi LLM, không cần mạng **(Claude đề xuất)**:

- Schema manifest (Pydantic) hợp lệ; `contract_type`, `role_code`, `checklist_topic` có trong `rules/codes.yaml` và `RoleCode`.
- Mỗi `anchor` xuất hiện đúng một lần trong `contract.txt` (sau NFC và gộp khoảng trắng như guardrail trích dẫn của spec agent §7.5).
- `illegal` có `legal_basis` không rỗng, `severity: critical`, `disadvantaged: []`; `unfavorable` có `severity` `medium` hoặc `low`.
- `legal_basis` tồn tại trong `laws/` và có hiệu lực tại `signed_date` (đọc YAML trong `laws/`, không cần Postgres). Bản độ bền (c) được đánh dấu để kiểm ngược: căn cứ **không** có hiệu lực.
- `rule_id` tồn tại trong `rules/`.
- Mức phủ ở mục 4.5 (chỉ tính nhãn `reviewed`).
- Tách tập ở mục 4.4.
- Không có chuỗi nào trông như dữ liệu thật: mã số thuế, CCCD, số điện thoại không theo quy ước giả ở mục 4.3 thì báo lỗi.

## 5. Hợp đồng mẫu `samples/`

- Chọn 3 hợp đồng `dev` đã duyệt: `mua_ban_hang_hoa`, `lao_dong`, `thue_tai_san` **(Claude đề xuất)**. Mỗi hợp đồng có đủ cả Sai luật lẫn Bất lợi, để người xem CV thấy cả hai phần trong 1–2 phút.
- `scripts/eval/promote_sample.py <contract_id>` sinh `.docx`, chép vào `samples/`, thêm dòng vào `samples/samples.yaml` (schema của spec backend §15.1: `id`, `label`, `file`, `mime`, `default_role`; `default_role` lấy từ `run_role`).
- Hợp đồng mua bán tạm do plan backend tạo được thay bằng bản này.
- Mẫu ở `samples/` vẫn nằm trong tập `dev`, nên chỉ số của chúng có thể đẹp hơn trung bình do được nhìn nhiều khi sửa prompt. Báo cáo eval ghi riêng chỉ số của nhóm mẫu demo.
- Sinh fixture thật cho frontend (spec agent §6.3) từ chính các mẫu này.

## 6. Bộ chạy

### 6.1. Cách tiếp cận (người dùng chốt 2026-12-04)

| Cách | Đánh giá |
|---|---|
| **1. Tự viết bằng Python (chọn)** | Gọi thẳng `run_agent`; dùng lại định tuyến, giới hạn tốc độ, trace của `src/llm`; mọi cách chấm nằm trong repo; tự viết phần chạy tiếp, cache, báo cáo |
| 2. Framework eval (Inspect AI, promptfoo, DeepEval) | Có sẵn giao diện xem log, chạy song song; nhưng phải ép agent nhiều bước vào khuôn của framework, định tuyến provider bị lặp, che phần kỹ năng muốn khoe |
| 3. Chỉ dùng dịch vụ ngoài (Langfuse, Braintrust) | Có dashboard; vẫn phải tự viết phần chấm, phụ thuộc mạng |

Người dùng chốt thêm: dùng **Langfuse** để quan sát trace và xem kết quả eval (mục 9). Phần chấm vẫn nằm trong repo; Langfuse chỉ hiển thị.

### 6.2. Luồng

```
validate ─► run (mỗi hợp đồng × N lần) ─► score (code) ─► judge (LLM) ─► report
                 │                              │               │            │
                 ▼                              ▼               ▼            ▼
      runs/<eval_id>/<contract>/<i>/   score.json        judge.json   summary.json, summary.md
      events.jsonl, trace.jsonl                                       + đẩy score lên Langfuse
```

Mỗi bước là một lệnh con, đọc kết quả của bước trước từ đĩa. Chạy lại `score` hay `judge` không phải chạy lại agent.

### 6.3. `run`

- Gọi `run_agent` trực tiếp (không qua API), với `RunInput` dựng từ manifest: `contract` = `contract.txt` (hoặc `.docx` nếu có), `content_origin = "sample"`, `role = run_role`, `upload_date`. Agent dùng **đúng cấu hình và ngân sách như bản chạy thật** (spec agent §14), để số đo phản ánh demo.
- `LawStore` là `HybridLawStore` trên Postgres thật (kho luật đã đồng bộ); `RulesEngine`, `Checklists` thật. Bộ chạy từ chối chạy nếu `law_index_meta` báo kho chưa đồng bộ.
- Mỗi lượt chạy ghi `events.jsonl` (sự kiện, đúng định dạng fixture) và `trace.jsonl` vào `evals/results/runs/<eval_id>/<contract_id>/<i>/`.
- **Chạy tiếp:** một lượt đã có `events.jsonl` kết thúc bằng `run_finished` thì bỏ qua. Lượt dở dang (bị ngắt, `LLMUnavailable` ở B1/B2) chạy lại từ đầu. `--retry-failed` chạy lại cả lượt kết thúc bằng `error`.
- **Song song:** `--concurrency` mặc định 2 **(Claude đề xuất)**; giới hạn tốc độ vẫn do `RateLimiter` của `src/llm` giữ.
- `eval_id` = `YYYY-MM-DD-<6 ký tự hash cấu hình>`. Hash cấu hình gồm: git SHA của mã nguồn, `{prompt_id: version}`, hash của `rules/`, `corpus_hash` của kho luật, cấu hình định tuyến LLM (provider/model theo `purpose`), danh sách hợp đồng và `N`. Ghi đủ các thành phần vào `evals/results/runs/<eval_id>/config.json`.
- Tùy chọn: `--split dev|holdout|all`, `--contracts mb-01,ld-02`, `--repeats N`, `--langfuse/--no-langfuse`.

### 6.4. Lệnh

```powershell
uv run python -m src.evals.cli validate
uv run python -m src.evals.cli run --split dev --repeats 3
uv run python -m src.evals.cli score <eval_id>
uv run python -m src.evals.cli judge <eval_id>
uv run python -m src.evals.cli report <eval_id> --baseline evals/results/baseline.json
uv run python -m src.evals.cli triage <eval_id>
uv run python -m src.evals.cli calibrate
```

`run` mặc định chạy tiếp `score`, `judge`, `report` khi xong **(Claude đề xuất)**.

## 7. Chấm bằng code

### 7.1. Khớp finding với nhãn

Lấy báo cáo cuối từ sự kiện `report_ready` (finding sau B5). Một finding **khớp** một nhãn khi:

1. **Vị trí:**
   - Nhãn có `anchor`: `anchor` nằm trong nguyên văn điều khoản `clause_id` của finding, hoặc `quote` của finding và `anchor` chung ít nhất một chuỗi con 12 ký tự. Sự kiện không chứa nguyên văn điều khoản, nên bộ chấm tự chạy lại `read_contract` + `segment_clauses` (hàm thuần, xác định) trên file đầu vào để có bảng `clause_id` → nguyên văn **(Claude đề xuất)**.
   - Nhãn có `checklist_topic`: finding `source = checklist` có `rule_id == "checklist:<topic>"`. Hiện plan agent Task 13 để `rule_id` trống với finding checklist; plan eval sửa thành dạng này (mục 13).
2. **Loại:** cùng `category`.
3. **Nhóm:** cùng `group`, hoặc `group` nằm trong `also_accept_groups`.

Gán khớp một-một bằng thuật toán tham lam theo thứ tự: khớp cả vị trí và nhóm trước, độ tin cậy cao trước. Một nhãn chỉ khớp một finding; finding trùng lặp thứ hai tính là báo nhầm **(Claude đề xuất)**.

Finding không khớp nhãn nào:

- trùng một mục `acceptable` (cùng vị trí, loại, nhóm): bỏ qua, không tính vào precision;
- còn lại: báo nhầm, và được đưa vào `triage` nếu chưa từng được phân loại.

Khớp vị trí và loại nhưng sai nhóm: tính là **lệch nhóm**, đếm riêng, không khớp.

### 7.2. Thuộc tính của cặp đã khớp

| Thuộc tính | Cách chấm |
|---|---|
| Căn cứ đúng (`illegal`) | Mọi `{law, article}` của nhãn có trong `legal_basis` của finding. Căn cứ thừa không trừ điểm, đếm riêng |
| Bên chịu thiệt đúng (`unfavorable`) | Tập bên của finding bằng tập bên của nhãn sau ánh xạ (mục 4.7). Ghi thêm: thiếu bên, thừa bên |
| Mức độ đúng (`unfavorable`) | `severity` trùng nhãn |
| Đề xuất qua được quy tắc | Với nhãn có `rule_id`: chạy lại quy tắc đó trên văn bản `suggestion` (code, không LLM); không còn hit thì đạt **(Claude đề xuất)** |

### 7.3. Chỉ số

Tính trên từng lượt chạy, rồi gộp qua `N` lần: trung bình, nhỏ nhất, lớn nhất.

**Phát hiện**

- Recall và precision theo từng nhóm L1–L5, B1–B5; gộp theo `category` (micro) và trung bình các nhóm (macro).
- **Precision Sai luật** (finding `illegal` đúng / mọi finding `illegal`): chỉ số quan trọng nhất, vì báo nhầm Sai luật nguy hiểm hơn bỏ sót Bất lợi. Báo riêng ở đầu báo cáo.
- Báo nhầm trên bản sạch: số finding mỗi bản, tách theo `category`.
- Báo nhầm sát ngưỡng: số `negatives` bị bắn.
- Tỉ lệ lệch nhóm.
- Recall theo `source` (rule / checklist / llm) và theo loại hợp đồng.
- Độ ổn định: tỉ lệ nhãn được bắt ở cả `N` lần, ở một phần, và không lần nào.

**Tác dụng của B5** (lấy từ chuỗi `finding` / `finding_retracted` trong `events.jsonl`)

- Precision và recall **trước B5** (mọi finding đã phát, kể cả bị rút sau đó) và **sau B5** (báo cáo cuối).
- Số finding bị rút đúng (finding rút là báo nhầm) và rút nhầm (finding rút khớp một nhãn), theo mã kiểm tra của guardrail lấy từ trace.
- Số finding bị hạ cấp Sai luật → Bất lợi, và tỉ lệ hạ cấp đúng.

**Trích dẫn** (lấy từ trace guardrail, spec agent §15)

- Tỉ lệ finding bị rút vì trích dẫn hợp đồng không khớp nguyên văn.
- Tỉ lệ finding Sai luật bị hạ cấp hoặc rút vì căn cứ chưa qua `get_article` hoặc hết hiệu lực.
- Số đề xuất L1 của LLM bị code bỏ (spec quy tắc §14), gắn với nhãn L1 cùng vị trí nếu có: đề xuất trùng một nhãn L1 mà quy tắc không bắt là dấu hiệu quy tắc còn thủng.

**Giả định**: giả định mong đợi có mặt; giả định không mong đợi.

**Vận hành**: tỉ lệ lượt chạy `incomplete` và `error` theo mã; thời gian, số lời gọi LLM, token vào/ra mỗi lượt (từ `run_finished.stats`); số lần retrieval chỉ dùng BM25; provider/model đã dùng.

### 7.4. Số lần chạy

`N = 3` mặc định cho `dev`, `N = 3` cho `holdout` **(Claude đề xuất)**. Chạy nhanh khi đang sửa: `--repeats 1 --contracts ...`, kết quả ghi là `quick`, không dùng làm baseline.

## 8. LLM làm giám khảo

### 8.1. Phạm vi

Chỉ chấm cặp finding–nhãn **đã khớp** (mục 7.1). Báo nhầm và bỏ sót đã được code chấm; giám khảo không quyết định finding đúng hay sai.

### 8.2. Đầu vào, thang điểm, đầu ra

- `purpose = eval.judge`, đi qua `src/llm` như mọi lời gọi khác (định tuyến, xoay provider, trace).
- Prompt `src/prompts/eval_judge.md`, có `version` trong frontmatter và nằm trong `versions.lock` như prompt của agent (spec agent §11).
- Đầu vào: nguyên văn điều khoản, nhãn (`category`, `group`, `rationale` đã được người dùng duyệt), nguyên văn các điều luật căn cứ của nhãn (lấy từ `laws/`), `explanation` và `suggestion` của finding, kết quả "đề xuất qua được quy tắc" nếu có.
- Hai tiêu chí, thang 1–3 **(Claude đề xuất)**:

| Tiêu chí | 3 | 2 | 1 |
|---|---|---|---|
| Giải thích | Đúng lý do pháp lý như `rationale`, đúng căn cứ | Đúng hướng nhưng thiếu hoặc mơ hồ một ý | Sai lý do, sai căn cứ, hoặc khẳng định pháp lý không có trong nguồn |
| Đề xuất viết lại | Sửa được lỗi, không tạo lỗi mới, dùng được ngay | Sửa được lỗi nhưng cần chỉnh thêm | Không sửa được lỗi, hoặc tạo lỗi mới |

- Đầu ra JSON: `{explanation_score, suggestion_score, reason}`. `reason` là câu ngắn tiếng Việt. Schema sai thì sửa 1 lần như mọi lời gọi JSON khác; vẫn sai thì ghi `judge_error`, không tính.

### 8.3. Chống thiên vị và hiệu chỉnh

- **Khác họ model:** model giám khảo phải thuộc họ khác mọi model agent đã dùng trong lượt chạy đó (đọc `run_finished.stats.models`). Định tuyến `eval.judge` có danh sách riêng; bộ chạy bỏ qua provider cùng họ. Họ model khai trong cấu hình định tuyến (`family`) **(Claude đề xuất)**. Không lấy model cùng họ.
- **Model trả phí cho giám khảo (người dùng chốt 2026-12-04):** danh sách `eval.judge` được có provider trả phí, đặt sau các provider miễn phí khác họ. Chỉ `purpose = eval.judge` được dùng provider trả phí; nạp cấu hình có provider trả phí ở `purpose` khác thì báo lỗi khởi động. Mỗi lần chạy eval có trần chi phí `judge_max_cost_usd` (mặc định 2 USD **(Claude đề xuất)**); chạm trần thì các cặp còn lại ghi `judge_skipped`. Chi phí giám khảo ghi trong báo cáo. Provider và model trả phí cụ thể chọn khi viết plan. Chỉ khi cả provider trả phí cũng không dùng được mới ghi `judge_skipped`.
- **Hiệu chỉnh:** `evals/judge/calibration.yaml` chứa khoảng 30 cặp finding–nhãn do người dùng tự chấm theo thang trên, phủ cả ba mức. `calibrate` chạy giám khảo trên bộ này và tính mức khớp: tỉ lệ trùng điểm và Cohen's kappa có trọng số.
- Mọi báo cáo có điểm giám khảo ghi kèm mức khớp của lần hiệu chỉnh gần nhất với cùng model và cùng `version` prompt. Đổi model hoặc prompt giám khảo thì chạy lại `calibrate`; thiếu kết quả hiệu chỉnh thì báo cáo ghi "chưa hiệu chỉnh" cạnh điểm.
- Chưa đặt ngưỡng kappa tối thiểu. Lần hiệu chỉnh đầu là mốc; người dùng quyết định ngưỡng sau khi thấy số liệu **(Claude đề xuất)**.

### 8.4. Chỉ số giám khảo

Điểm trung bình hai tiêu chí, phân bố 1/2/3, theo `category` và theo `source`. Danh sách cặp điểm 1 kèm `reason` để người dùng xem.

## 9. Langfuse

### 9.1. Vai trò

- Nơi xem trace của **mọi** lượt chạy: eval, CLI, và lượt chạy qua API của demo.
- Nơi xem kết quả eval: dataset, experiment run, score.
- Không phải nguồn sự thật của kết quả eval: nguồn là file trong `evals/results/`. Langfuse lỗi hay mất dữ liệu thì eval vẫn chấm và báo cáo được.

### 9.2. Gói dịch vụ

Langfuse Cloud, gói miễn phí; không tự host vì Langfuse v3 tự host cần thêm ClickHouse, Redis và kho đối tượng, quá nặng so với nền tảng miễn phí đang dùng **(Claude đề xuất)**. Hạn mức gói miễn phí (số sự kiện mỗi tháng, thời gian giữ dữ liệu), vùng dữ liệu (EU/US), phiên bản Python SDK, và tính năng chia sẻ công khai một trace **(cần kiểm)** trên tài liệu Langfuse khi viết plan.

Khi vượt hạn mức: trace lượt chạy demo chỉ gửi theo tỉ lệ mẫu (`LANGFUSE_SAMPLE_RATE`, mặc định 1.0) **(Claude đề xuất)**; eval luôn gửi đủ.

### 9.3. `LangfuseTraceSink`

- Cài interface `TraceSink` của spec agent §15. Code agent không đổi điểm ghi.
- `CompositeTraceSink` gửi mỗi dòng trace tới nhiều sink: backend dùng `PostgresTraceSink` + `LangfuseTraceSink`; eval dùng `JsonlTraceSink` + `LangfuseTraceSink`.
- Ánh xạ: một lượt chạy là một trace (`trace_id` = `run_id`); mỗi bước B1–B5 là một span; mỗi lời gọi LLM là một generation (model, token, thời gian, `{prompt_id: version}`); mỗi tool call là một span con; mỗi quyết định guardrail là một event (mã kiểm tra, `finding_id`, giữ/rút/hạ cấp). Tag: `content_origin`, `entry` (`api`/`cli`/`eval`), `eval_id` nếu có.
- Gửi bất đồng bộ, không chặn lượt chạy. Lỗi mạng, 4xx, 5xx: bỏ dòng đó, đếm vào `run_finished.stats.trace_export_errors` **(Claude đề xuất)**, ghi log metadata. Không có khóa Langfuse trong `.env` thì sink không bật.
- `.env.example` thêm `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` với giá trị giả.

### 9.4. Nội dung trong trace (người dùng chốt 2026-12-04)

Mặc định, mọi sink, kể cả Langfuse, dùng bộ lọc khóa cấm hiện có (`text`, `content`, `prompt`, `quote`, `query`, `messages`): trace chỉ có metadata.

**Ngoại lệ duy nhất: chế độ nội dung cho eval.** Khi cả ba điều kiện đúng, `LangfuseTraceSink` được gửi thêm prompt đầy đủ, phản hồi của LLM, tham số và kết quả tool:

1. Lượt chạy do bộ chạy eval khởi động (`entry = "eval"`);
2. `content_origin = "sample"`;
3. Cờ `trace_content: true` được bật rõ ràng (`--trace-content` hoặc `EVAL_TRACE_CONTENT=1`).

Thực thi bằng code:

- `build_trace_sinks(entry, content_origin, trace_content)` là chỗ duy nhất dựng sink. `trace_content=True` với `entry != "eval"` hoặc `content_origin != "sample"`: ném `ConfigError`, lượt chạy không bắt đầu.
- `build_services` của backend không có tham số `trace_content`; backend luôn dựng sink với `trace_content=False`.
- Chỉ `LangfuseTraceSink` nhận nội dung. `JsonlTraceSink` và `PostgresTraceSink` vẫn lọc khóa cấm trong mọi chế độ, để `evals/results/` không chứa prompt.
- Test với đầu vào cố ý vi phạm (mục 11).

`CLAUDE.md` mục 7 ghi ngoại lệ này (mục 13).

### 9.5. Kết quả eval trên Langfuse

- Mỗi hợp đồng là một dataset item trong dataset `contract-eval` (đầu vào: `contract_id`, `contract_type`, `run_role`; đầu ra mong đợi: danh sách nhãn đã duyệt, không kèm văn bản hợp đồng).
- Mỗi lần `run` là một experiment run tên `eval_id`; mỗi lượt chạy liên kết trace của nó với dataset item.
- `report` đẩy score lên trace: recall, precision theo `category`, precision Sai luật, số báo nhầm, điểm giám khảo trung bình. Score là số; tên score cố định trong `src/evals/langfuse_push.py`.
- Đẩy lên chỉ là bản sao; lỗi đẩy thì `report` vẫn ghi file và in cảnh báo.

## 10. Kết quả và báo cáo

### 10.1. Nơi lưu

```
evals/results/
├── runs/<eval_id>/          # events.jsonl, trace.jsonl, score.json, judge.json mỗi lượt; không commit
├── <eval_id>.json           # tóm tắt chỉ số + config; commit
├── <eval_id>.md             # bảng đọc được; commit
├── baseline.json            # bản sao tóm tắt của baseline hiện tại; commit
└── retrieval-YYYY-MM-DD.json  # của spec kho luật mục 11
```

- `runs/` vào `.gitignore` **(Claude đề xuất)**: nặng, và chứa nguyên văn hợp đồng mẫu qua `quote`. Hợp đồng mẫu không nhạy cảm, nhưng không cần nằm trong lịch sử git hai lần.
- Đổi baseline là quyết định của người dùng: `report --promote-baseline` chép tóm tắt thành `baseline.json`. Chỉ lần chạy đầy đủ (không `quick`) với `--split all` mới được làm baseline.

### 10.2. Nội dung báo cáo

`<eval_id>.md` gồm, theo thứ tự:

1. Cấu hình: ngày, git SHA, model theo `purpose`, `version` prompt, hash `rules/`, `corpus_hash`, `N`, tập.
2. Chỉ số chính: precision Sai luật, recall/precision theo `category`, báo nhầm trên bản sạch, kèm chênh lệch so với baseline (`+0.05`, `-0.10`).
3. Bảng theo nhóm L1–L5, B1–B5.
4. Trước/sau B5.
5. Trích dẫn và guardrail.
6. Giám khảo, kèm mức khớp hiệu chỉnh.
7. Nhóm mẫu demo (mục 5).
8. Vận hành: thời gian, lời gọi, token, tỉ lệ `incomplete`.
9. Retrieval: dòng tóm tắt từ file `retrieval-*.json` mới nhất (recall@5, recall@10, MRR theo chế độ).
10. Danh sách nhãn không lần nào bắt được, và finding báo nhầm (chỉ `id` nhãn và vị trí, không chép nguyên văn).

### 10.3. README

README thêm mục "Kết quả eval": bảng chỉ số chính của baseline hiện tại, ngày chạy, link tới `<eval_id>.md`, link tới vài trace công khai trên Langfuse nếu tính năng chia sẻ dùng được (mục 9.2). Cập nhật khi đổi baseline.

## 11. Test

Không gọi LLM, không cần mạng:

| Phần | Test |
|---|---|
| `validate` | Mỗi điều kiện ở mục 4.8 có một manifest vi phạm trong `tests/fixtures/evals/` |
| Khớp | Bảng tình huống: khớp đúng; sai nhóm nhưng trong `also_accept_groups`; lệch nhóm; hai finding cùng nhãn (cái thứ hai là báo nhầm); `acceptable`; nhãn checklist; anchor nằm ở điều khoản khác |
| Chỉ số | Bộ dữ liệu nhỏ dựng tay có đáp án chỉ số tính trước; gộp `N` lần; trước/sau B5 từ chuỗi sự kiện có `finding_retracted` và `replaced_by` |
| Chạy tiếp | Thư mục `runs/` có lượt xong, lượt dở, lượt lỗi: chỉ lượt dở chạy lại; `--retry-failed` chạy cả lượt lỗi |
| Giám khảo | `FakeLLM`: JSON sai → sửa 1 lần → `judge_error`; cùng họ model → bỏ qua provider; hết provider miễn phí khác họ → dùng provider trả phí; chạm `judge_max_cost_usd` → `judge_skipped`; provider trả phí trong `purpose` khác → lỗi khởi động |
| Langfuse | Client giả: ánh xạ span/generation/event; lỗi mạng không làm lượt chạy dừng và tăng `trace_export_errors` |
| Chế độ nội dung | `trace_content=True` với `entry="api"` → `ConfigError`; với `content_origin="upload"` → `ConfigError`; ở chế độ nội dung, `JsonlTraceSink` vẫn không có khóa cấm; backend `build_services` không truyền được `trace_content` |

CI chạy `validate` và các test trên. Eval thật chạy tay.

## 12. Bố cục mã nguồn

```
src/evals/
├── dataset.py        # Pydantic manifest, nạp dataset, validate
├── runner.py         # run: dựng RunInput, chạy run_agent, chạy tiếp, song song
├── match.py          # khớp finding–nhãn
├── metrics.py        # chỉ số, gộp N lần, trước/sau B5
├── judge.py          # giám khảo, hiệu chỉnh
├── report.py         # summary.json, summary.md, so baseline
├── langfuse_push.py  # dataset, experiment run, score
└── cli.py
src/agent/trace.py    # thêm CompositeTraceSink, build_trace_sinks (sửa)
src/llm/langfuse_sink.py  # LangfuseTraceSink
src/prompts/eval_judge.md, eval_draft_contract.md
scripts/eval/
├── draft_coverage.py
├── draft_contract.py
├── review_sheet.py
├── build_docx.py
└── promote_sample.py
docs/eval/            # phiếu duyệt khung, phiếu duyệt nhãn, phiếu phân loại
```

Vị trí `LangfuseTraceSink` trong `src/llm/` hay `src/agent/`: người viết plan chọn theo chỗ `TraceSink` đang nằm (plan agent đặt ở `src/agent/trace.py`) **(Claude đề xuất: cùng chỗ với `TraceSink`)**.

## 13. Thay đổi kéo theo khi spec được duyệt

- **`CLAUDE.md`**: mục 2 (Eval: spec đã duyệt), mục 5.1 (H11 "Đã chốt"; H12 "Đã chốt, exporter Langfuse"; H13 nội dung mẫu chốt), mục 5.3 (H11, H12, H13), mục 7 thêm ngoại lệ: "Trace gửi lên Langfuse được chứa nội dung chỉ khi lượt chạy do bộ chạy eval khởi động, trên hợp đồng tự soạn (`content_origin = sample`), với cờ `trace_content` bật rõ ràng; code chặn mọi trường hợp khác (spec eval mục 9.4)", mục 10 (lệnh eval).
- **Spec agent**: §15 thêm `CompositeTraceSink`, `build_trace_sinks`, chế độ nội dung; §6.2 `run_finished.stats` thêm `trace_export_errors`; §13 finding nguồn `checklist` ghi mã chủ đề (ví dụ trong `rule_id` dạng `checklist:<topic>`), để bộ chấm khớp nhãn B2 thiếu điều khoản. Cấu hình định tuyến thêm trường `family` cho mỗi model và `purpose` mới `eval.judge`, `eval.draft`.
- **Spec backend**: `build_services` dựng `PostgresTraceSink` + `LangfuseTraceSink` (metadata), `.env.example` thêm ba biến Langfuse; `samples/` lấy từ `promote_sample.py`.
- **Spec quy tắc**: §14 trỏ tới mục 7.3 của spec này cho chỉ số đề xuất L1 bị bỏ.
- **Plan frontend**: fixture thật sinh từ hợp đồng trong `samples/` mới.
- **`docs/architecture.md`, `docs/tech-stack.md`**: dòng Eval, exporter tracing, Langfuse.
- **`.gitignore`**: `evals/results/runs/`.

### 13.1. Thứ tự triển khai

Plan eval chạy sau plan agent (cần `run_agent`, `TraceSink`, `FakeLLM`) và sau khi kho luật đã đồng bộ ít nhất các văn bản có căn cứ trong dataset **(Claude đề xuất)**.

Các sửa đổi code agent và backend ở mục 13 (`CompositeTraceSink`, `build_trace_sinks`, `trace_export_errors`, mã chủ đề trong finding checklist, `family` và `purpose` mới trong định tuyến, `build_services`) là task trong plan eval, sửa code đã có, như cách spec quy tắc mục 13.1 làm **(Claude đề xuất)**. Plan agent và plan backend chỉ được sửa tài liệu cho khớp khi spec này được duyệt, không thêm task.

Plan eval phủ toàn bộ quy trình đến baseline, có các điểm dừng chờ người dùng dưới đây. Mức phủ ở mục 4.5 gắn với quy tắc đợt 2 hoặc checklist chưa duyệt: `validate` chỉ cảnh báo (`pending`), không báo lỗi; mức phủ của quy tắc đã duyệt thì báo lỗi **(Claude đề xuất)**. Thứ tự:

1. `dataset.py`, `validate`, `match.py`, `metrics.py`, test: không phụ thuộc gì ngoài schema.
2. `LangfuseTraceSink`, `CompositeTraceSink`, `build_trace_sinks`, chế độ nội dung, test.
3. Bộ chạy, giám khảo, báo cáo, đẩy Langfuse.
4. **Dừng chờ người dùng:** phiếu duyệt khung (mục 4.6 bước 1).
5. Soạn kế hoạch cài lỗi và hợp đồng, theo đợt loại hợp đồng; **dừng chờ người dùng** duyệt nhãn mỗi đợt. Ba loại có quy tắc và checklist đợt 1 làm trước: `mua_ban_hang_hoa`, `lao_dong`, `dich_vu`.
6. Lần chạy đầu trên `dev`, phân loại; **dừng chờ người dùng** phân loại.
7. Bộ hiệu chỉnh giám khảo: **dừng chờ người dùng** chấm 30 cặp.
8. Chạy đầy đủ `--split all`, người dùng chốt baseline, cập nhật README, đưa mẫu lên `samples/`.

## 14. Giới hạn đã biết

- Lỗi cài có chủ đích thường rõ ràng hơn lỗi ngoài đời. Khung từ mẫu chính thức giảm bớt nhưng không loại được; recall đo được có thể cao hơn thực tế.
- Lỗi có sẵn trong khung chỉ được phát hiện khi agent báo ra (qua phân loại). Lỗi có sẵn mà agent không báo sẽ không có nhãn, nên recall không tính được phần đó.
- 24 hợp đồng là nhỏ: chỉ số theo nhóm có ít mẫu, khoảng dao động rộng. Báo cáo ghi số nhãn của từng nhóm cạnh mỗi chỉ số.
- Giám khảo và agent đều là LLM miễn phí; hiệu chỉnh 30 cặp chỉ cho biết mức khớp sơ bộ.
- Nhãn do một người duyệt (người dùng), không có người duyệt thứ hai; không đo được độ đồng thuận giữa người gán nhãn.

## 15. Quyết định của Claude cần người dùng xem

1. Mẫu chính thức kèm văn bản pháp luật làm khung; không chép mẫu từ trang thương mại; khung LLM cho loại không có mẫu (mục 4.2).
2. Quy ước dữ liệu giả và dòng ghi chú đầu hợp đồng (mục 4.3).
3. Cỡ 24 hợp đồng: 18 cài lỗi, 3 sạch, 3 độ bền (mục 4.4).
4. Tách `dev`/`holdout`, quy tắc không sửa theo `holdout` (mục 4.4).
5. Mức phủ tối thiểu, có trường hợp sát ngưỡng âm tính (mục 4.5).
6. Định vị bằng `anchor`, định danh bên bằng `key` + `role_code` (mục 4.7).
7. Kiểm chéo dataset bằng `RulesEngine` trước khi duyệt (mục 4.6).
8. Ba hợp đồng mẫu demo: mua bán, lao động, thuê tài sản (mục 5).
9. Bộ chấm tự chạy lại `segment_clauses` để lấy nguyên văn điều khoản (mục 7.1).
10. Khớp một-một tham lam; finding trùng là báo nhầm (mục 7.1).
11. Kiểm đề xuất viết lại bằng chính quy tắc (mục 7.2).
12. `N = 3`; chạy `quick` không làm baseline (mục 7.4).
13. Thang giám khảo 1–3 cho hai tiêu chí; khác họ model; hiệu chỉnh 30 cặp, chưa đặt ngưỡng kappa (mục 8).
14. Langfuse Cloud gói miễn phí; tỉ lệ mẫu cho trace demo; `trace_export_errors` (mục 9).
15. `evals/results/runs/` không commit; người dùng chốt baseline (mục 10.1).
16. `--concurrency 2`; `run` tự chạy tiếp `score`, `judge`, `report` (mục 6).
17. Trần chi phí giám khảo 2 USD mỗi lần chạy eval; provider trả phí chỉ được dùng cho `eval.judge` (mục 8.3).
18. Sửa code agent/backend là task trong plan eval; `validate` chỉ cảnh báo với mức phủ còn chờ duyệt (mục 13.1).

## 16. Còn mở

- Mẫu hợp đồng chính thức nào có cho từng loại hợp đồng; điều khoản về đối tượng không được bảo hộ quyền tác giả (mục 4.2).
- Hạn mức, vùng dữ liệu, SDK và chia sẻ công khai của Langfuse Cloud (mục 9.2).
- Danh sách provider và họ model cho `eval.judge`, gồm provider trả phí (phụ thuộc câu hỏi provider còn mở ở spec agent §19).
- Ngưỡng kappa tối thiểu cho giám khảo, sau lần hiệu chỉnh đầu (mục 8.3).
- Lỗi dựa trên quy tắc đợt 2 và nội dung checklist: chờ spec quy tắc mục 13.1.
