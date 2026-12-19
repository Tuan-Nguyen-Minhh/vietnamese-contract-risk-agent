# Đề xuất duyệt câu recall — batch C (45/2019/QH14, 20/2023/QH15, 143/2025/QH15)

Reviewer lượt đầu, chỉ ĐỀ XUẤT — chưa sửa `queries.yaml` hay phiếu gốc, người dùng soát lại trước khi chốt.

**Thống kê: 27 câu — OK 19, SỬA 8, LOẠI 0.**

| Văn bản | Số câu | OK | SỬA | LOẠI |
|---|---|---|---|---|
| 45/2019/QH14 (BLLĐ) | 16 | 9 | 7 | 0 |
| 20/2023/QH15 | 5 | 4 | 1 | 0 |
| 143/2025/QH15 | 6 | 6 | 0 | 0 |

Lưu ý tên văn bản: phiếu `20-2023-qh15.md` là Luật Giao dịch điện tử 2023 theo tiêu đề phiếu (không phải Luật Đất đai); phiếu `143-2025-qh15.md` ghi Luật Đầu tư 2025.

Hiệu lực: cả 27 câu có `on_date=2026-09-15`. BLLĐ bị cắt đến 28/02/2027 theo override nên mọi `on_date` đều trong hiệu lực; phiếu không cảnh báo hết hiệu lực cho câu nào trong batch này, không đề xuất sửa `on_date`. Cả 27 câu hiện có `must_not=[]` nên không có `must_not` nào để xét tính hợp lý.

## 45/2019/QH14 — Bộ luật Lao động 2019

## q068 — ĐỀ XUẤT: OK

Khớp khoản 1 Điều 69 ("Số lượng người tham gia thương lượng tập thể của mỗi bên do các bên thỏa thuận") và khoản 3 ("quyền mời tổ chức đại diện cấp trên... bên kia không được từ chối... không được vượt quá số lượng quy định tại khoản 1, trừ trường hợp được bên kia đồng ý"). Style clause đúng (thỏa thuận giữa hai bên); `group=null` giữ nguyên — thương lượng tập thể không thuộc nhóm rủi ro L1–L5/B1–B5 của hợp đồng cá nhân.

## q069 — ĐỀ XUẤT: SỬA

Ngữ nghĩa khớp Điều 74: khoản 1 "Tổ chức đào tạo, bồi dưỡng kỹ năng thương lượng tập thể", khoản 2 "cung cấp các thông tin, dữ liệu... thị trường lao động", khoản 3 hỗ trợ các bên đạt thỏa thuận. Nhưng style `clause` sai kiểu: câu là đề nghị UBND tỉnh (không phải bên của hợp đồng) huấn luyện/cung cấp dữ liệu, không phải đoạn điều khoản hợp đồng giả lập — đề xuất sửa `style: clause → legal`, giữ `expected` Điều 74.

## q070 — ĐỀ XUẤT: OK

Khớp khoản 3 Điều 42: thay đổi cơ cấu/công nghệ (khoản 1 điểm b: "Thay đổi quy trình, công nghệ...") thì "xây dựng và thực hiện phương án sử dụng lao động theo Điều 44; trường hợp có chỗ làm việc mới thì ưu tiên đào tạo lại". Câu lược các điều kiện "ảnh hưởng đến việc làm của nhiều người lao động"/"có chỗ làm việc mới" nhưng vẫn chỉ duy nhất Điều 42.

## q071 — ĐỀ XUẤT: OK

Câu hỏi tiếng Anh bao quát đúng hai mệnh đề: khoản 1 Điều 29 (các trường hợp tạm chuyển, tối đa 60 ngày cộng dồn/năm) và khoản 3 (lương theo việc mới, giữ lương cũ 30 ngày nếu thấp hơn, tối thiểu 85% lương cũ và không dưới lương tối thiểu). Style legal đúng.

## q072 — ĐỀ XUẤT: OK

Khớp khoản 4 Điều 34: người lao động bị kết án phạt tù không treo, "tử hình" hoặc bị cấm làm công việc theo bản án đã có hiệu lực là trường hợp chấm dứt hợp đồng. Giữ `group=null`: đây là căn cứ chấm dứt hợp pháp theo luật, không phải vượt ngưỡng L1/cấm L2/mất cân bằng B1.

## q073 — ĐỀ XUẤT: OK

Ba mệnh đề trong câu cùng ở Điều 163: khoản 2 "Trả... khoản tiền bảo hiểm xã hội, bảo hiểm y tế... để người lao động chủ động tham gia", khoản 4 bố trí chỗ ăn ở hợp vệ sinh, khoản 6 trả tiền tàu xe khi thôi việc. Câu lược điều kiện ở khoản 4 ("nếu có thỏa thuận") và khoản 6 (trừ chấm dứt trước hạn) nhưng Điều 163 vẫn là đáp án duy nhất; giữ `group=null` vì nghĩa vụ có điều kiện.

## q074 — ĐỀ XUẤT: SỬA

Ngữ nghĩa khớp khoản 1 Điều 47: làm việc "từ đủ 12 tháng trở lên mà bị mất việc làm... cứ mỗi năm làm việc trả 01 tháng tiền lương nhưng ít nhất bằng 02 tháng tiền lương". Đề xuất gắn `group: L1` (trợ cấp mất việc là ngưỡng tiền luật định, cùng họ với lương tối thiểu/thử việc ở README L1); giữ nguyên `expected`/`on_date`.

## q075 — ĐỀ XUẤT: OK

Paraphrase đúng danh sách Điều 204, đặc biệt khoản 3 "Vi phạm các quy định về trình tự, thủ tục tiến hành đình công" (cùng khoản 1, 2, 5, 6). Câu mơ hồ ở bề mặt ("không đáp ứng các điều kiện quy định") nhưng cụm "coi... là bất hợp pháp" chỉ duy nhất Điều 204 "Trường hợp đình công bất hợp pháp".

## q076 — ĐỀ XUẤT: OK

Khớp nguyên văn Điều 77: "Trong thời hạn 10 ngày kể từ ngày thỏa ước lao động tập thể được ký kết... gửi 01 bản... đến cơ quan chuyên môn về lao động thuộc Ủy ban nhân dân cấp tỉnh". Câu hỏi "tối đa bao lâu" đúng điểm duy nhất của điều.

## q077 — ĐỀ XUẤT: SỬA

Khớp khoản 1 Điều 54: "Doanh nghiệp cho thuê lại lao động phải ký quỹ và được cấp Giấy phép hoạt động cho thuê lại lao động". Đề xuất: (1) sửa "đặt cọc" thành "ký quỹ" trong câu hỏi — ký quỹ cấp phép khác đặt cọc hợp đồng; (2) gắn `group: L4` (chủ thể không đủ điều kiện/giấy phép kinh doanh, theo định nghĩa L4 ở README). Giữ `expected` Điều 54.

## q078 — ĐỀ XUẤT: SỬA

Khớp nguyên văn Điều 28: "Địa điểm làm việc được thực hiện theo hợp đồng lao động, trừ trường hợp hai bên có thỏa thuận khác". Đề xuất gắn `group: B1` — chuyển địa điểm đơn phương không thỏa thuận là một bên đơn phương sửa đổi hợp đồng (mẫu B1 ở README). Giữ `expected` Điều 28.

## q079 — ĐỀ XUẤT: OK

Khớp khoản 2 Điều 172: tổ chức người lao động "bị thu hồi đăng ký khi vi phạm về tôn chỉ, mục đích... hoặc... doanh nghiệp giải thể, phá sản". Hai nhánh trong câu hỏi (vi phạm tôn chỉ; công ty giải thể) đúng hai nhánh của khoản 2.

## q080 — ĐỀ XUẤT: SỬA

Khớp nguyên văn Điều 110: "Người lao động làm việc theo ca được nghỉ ít nhất 12 giờ trước khi chuyển sang ca làm việc khác". Đề xuất gắn `group: L1` (12 giờ là ngưỡng thời gian nghỉ tối thiểu luật định). Số "12 giờ" trong câu clause là bản chất của clause giả lập (điều khoản mô phỏng), không làm phép đo vô nghĩa.

## q081 — ĐỀ XUẤT: SỬA

Điều kỳ vọng đúng (khoản 1 Điều 160 cấm dùng người khuyết tật nhẹ từ 51% trở lên, nặng/đặc biệt nặng "làm thêm giờ, làm việc vào ban đêm, trừ trường hợp người lao động là người khuyết tật đồng ý"), nhưng câu hỏi thêm yêu cầu "đồng ý bằng văn bản" mà nguyên văn khoản 1 không có, đồng thời lược ngưỡng 51%. Đề xuất bỏ "bằng văn bản" khỏi câu hỏi, giữ `expected` Điều 160.

## q082 — ĐỀ XUẤT: SỬA

Khớp khoản 3 Điều 113: "Trường hợp do thôi việc, bị mất việc làm mà chưa nghỉ hằng năm hoặc chưa nghỉ hết số ngày nghỉ hằng năm thì được người sử dụng lao động thanh toán tiền lương cho những ngày chưa nghỉ". Đề xuất gắn `group: L1` (nghĩa vụ trả tiền theo ngày phép luật định; trả thiếu là dưới ngưỡng). Giữ `expected` Điều 113.

## q083 — ĐỀ XUẤT: OK

Khớp nguyên văn một câu của Điều 157: "Chính phủ quy định điều kiện, trình tự, thủ tục cấp, cấp lại, gia hạn, thu hồi giấy phép lao động..." — câu hỏi tiếng Anh liệt kê đúng các động từ cấp/cấp lại/gia hạn/thu hồi. Đây là điều ủy quyền (stub) nhưng vẫn là đáp án duy nhất theo từ khóa; giữ `group=null` (thủ tục cấp phép do Chính phủ quy định, không phải rủi ro điều khoản L/B).

## 20/2023/QH15 — Luật Giao dịch điện tử 2023

## q024 — ĐỀ XUẤT: OK

Khớp nguyên văn Điều 2: "áp dụng đối với cơ quan, tổ chức, cá nhân trực tiếp tham gia giao dịch điện tử hoặc có liên quan đến giao dịch điện tử" — câu hỏi "thực hiện hoặc có liên quan tới" paraphrase đúng hai nhánh.

## q025 — ĐỀ XUẤT: OK

Khớp khoản 1 Điều 52 ("hiệu lực thi hành từ ngày 01 tháng 7 năm 2024") và khoản 2 ("Luật Giao dịch điện tử số 51/2005/QH11 hết hiệu lực kể từ ngày Luật này có hiệu lực thi hành, trừ trường hợp quy định tại Điều 53"). Cả hai mệnh đề của câu hỏi đều ở Điều 52.

## q026 — ĐỀ XUẤT: OK

Khớp khoản 1 Điều 34: hợp đồng từ tương tác hệ thống thông tin tự động "không bị phủ nhận giá trị pháp lý chỉ vì không có sự kiểm tra hay can thiệp của con người vào từng hành động cụ thể... hay vào hợp đồng". Câu hỏi "không có sự can thiệp của con người" đúng điểm này.

## q027 — ĐỀ XUẤT: SỬA

Điều 46 vẫn đúng kỳ vọng (khoản 4 điểm a–c: hệ thống "bảo đảm an toàn", "Gắn duy nhất với một cơ quan, tổ chức hoặc cá nhân", "Bảo đảm chính xác thời gian... từ nguồn thời gian chuẩn quốc gia"), nhưng câu hỏi liệt kê đủ cả ba điều kiện a/b/c rồi mới hỏi có làm bằng chứng không — câu tự chứa đáp án, phép đo chỉ còn khớp từ khóa với khoản 4. Đề xuất viết lại bỏ phần liệt kê điều kiện (ví dụ chỉ hỏi lịch sử giao dịch trên tài khoản điện tử có giá trị chứng minh không), giữ `expected` Điều 46.

## q028 — ĐỀ XUẤT: OK

Khớp khoản 2 Điều 11: giá trị chứng cứ căn cứ vào "độ tin cậy của cách thức khởi tạo, gửi, nhận hoặc lưu trữ thông điệp dữ liệu; cách thức bảo đảm và duy trì tính toàn vẹn...; cách thức xác định người khởi tạo, gửi, nhận thông điệp dữ liệu". Email là ví dụ thông điệp dữ liệu hợp lệ, điều kỳ vọng duy nhất.

## 143/2025/QH15 — Luật Đầu tư 2025

## q007 — ĐỀ XUẤT: OK

Khớp khoản 2 điểm b Điều 25: Thủ tướng Chính phủ chấp thuận dự án khoản 3 Điều 24 có "yêu cầu di dân tái định cư từ 20.000 người trở lên ở miền núi". Con số 30.000 vượt ngưỡng này và phân biệt rõ với khoản 3 điểm b (Chủ tịch UBND cấp tỉnh, từ 10.000 người ở miền núi) — khoản 2 điểm b là đáp án duy nhất.

## q008 — ĐỀ XUẤT: OK

Khớp khoản 3 Điều 46: "Cơ quan quản lý nhà nước về đầu tư và nhà đầu tư có trách nhiệm cập nhật đầy đủ, kịp thời, chính xác các thông tin liên quan vào Hệ thống thông tin quốc gia về đầu tư"; khoản 2 Bộ Tài chính vận hành hệ thống. Câu hỏi "truyền tải và bổ sung dữ liệu lên nền tảng... tập trung" paraphrase đúng nghĩa vụ cập nhật thông tin.

## q009 — ĐỀ XUẤT: OK

Khớp Điều 8: khoản 1 nguyên tắc tiếp cận thị trường như nhà đầu tư trong nước trừ khoản 2, khoản 3 điểm a "Tỷ lệ sở hữu vốn điều lệ của nhà đầu tư nước ngoài" và điểm c "Phạm vi hoạt động đầu tư" — đúng hai yếu tố câu hỏi nêu (tỷ lệ góp vốn, phạm vi kinh doanh so với cá nhân trong nước).

## q010 — ĐỀ XUẤT: OK

Khớp khoản 3 điểm b Điều 45: dự án "sử dụng nguồn vốn khác" thì cơ quan quản lý nhà nước về đầu tư/chuyên ngành kiểm tra, giám sát, đánh giá "mục tiêu, sự phù hợp của dự án đầu tư với quy hoạch và chủ trương đầu tư". "Nguồn tiền ngoài ngân sách" = vốn khác, "tương thích với quy hoạch" = phù hợp với quy hoạch; phân biệt được với khoản 3 điểm c (cơ quan đăng ký đầu tư kiểm nội dung Giấy chứng nhận).

## q011 — ĐỀ XUẤT: OK

Khớp khoản 1 Điều 29: "việc chấp thuận chủ trương đầu tư phải được thực hiện trước khi nhà đầu tư thực hiện dự án đầu tư" đối với dự án thuộc diện chấp thuận chủ trương. Khởi công trước văn bản đồng ý chủ trương là đúng tình huống khoản 1 (phân biệt với khoản 2 về Giấy chứng nhận đăng ký đầu tư).

## q012 — ĐỀ XUẤT: OK

Khớp khoản 4 Điều 49: "Kinh phí xây dựng và tổ chức thực hiện chương trình xúc tiến đầu tư được bố trí từ ngân sách nhà nước và các nguồn hỗ trợ hợp pháp khác", trong bối cảnh khoản 3 giao UBND cấp tỉnh tổ chức chương trình xúc tiến đầu tư thuộc địa bàn. Câu hỏi về nguồn tiền thu hút vốn đúng điểm khoản 4.

## Cảnh báo phủ

Áp dụng đề xuất trên: **LOẠI 0/27** — không văn bản nào rơi xuống dưới ngưỡng reviewed (mỗi văn bản ≥4; BLLĐ ≥15):

- 45/2019/QH14: giữ 16/16 (ngưỡng ≥15) — chỉ chịu thêm tối đa 1 LOẠI khi người dùng soát lại.
- 20/2023/QH15: giữ 5/5 (ngưỡng ≥4) — chỉ chịu thêm tối đa 1 LOẠI.
- 143/2025/QH15: giữ 6/6 (ngưỡng ≥4) — chịu thêm tối đa 2 LOẠI.
