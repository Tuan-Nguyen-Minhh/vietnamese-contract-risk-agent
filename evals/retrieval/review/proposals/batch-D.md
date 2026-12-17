# Batch D — Đề xuất duyệt lượt đầu cho `evals/retrieval/queries.yaml`

Người soát: reviewer lượt đầu (chỉ ĐỀ XUẤT, người dùng chốt duyệt cuối).
Phạm vi: 4 phiếu đối chiếu `210-2026-nd-cp.md` (9 câu), `145-2020-nd-cp.md` (8 câu),
`91-2025-qh15.md` (8 câu), `135-2025-qh15.md` (7 câu) — tổng 32 câu.
Tiêu chí đối chiếu nghĩa: nguyên văn IN TRONG PHIẾU; riêng `must_not`/hiệu lực của
q141, q146, q145 có kiểm thêm `laws/effective/` và logic gộp override trong
`src/retrieval/corpus.py` (dòng 101: `effective_to = min(ends)`).

## Thống kê

| Văn bản | OK | LOẠI | SỬA | Tổng |
|---|---|---|---|---|
| 210/2026/NĐ-CP | 7 | 0 | 2 | 9 |
| 145/2020/NĐ-CP | 6 | 0 | 2 | 8 |
| 91/2025/QH15 | 7 | 0 | 1 | 8 |
| 135/2025/QH15 | 6 | 0 | 1 | 7 |
| **Tổng** | **26** | **0** | **6** | **32** |

## Chi tiết từng câu

### 210/2026/NĐ-CP

## q029 — ĐỀ XUẤT: OK

Điều 25 khoản 2: trường hợp điều chỉnh thời gian/tiến độ "dẫn đến vượt thời gian thực hiện dự án thì chủ đầu tư phải báo cáo người quyết định đầu tư... trước khi các bên thỏa thuận điều chỉnh". Câu hỏi (PPP, thông báo trước khi thay đổi lịch trình) là diễn đạt rút gọn của đúng khoản này; `on_date` 2026-09-15 nằm sau mốc hiệu lực 01/7/2026 (Điều 32 khoản 1).

## q030 — ĐỀ XUẤT: OK

Điều 32 khoản 1: hiệu lực từ 01/7/2026; khoản 2 điểm a: hết hiệu lực Nghị định 37/2015/NĐ-CP và 50/2021/NĐ-CP. Câu clause "chỉ sau ngày 1/7/2026, vì các quy định của Nghị định trước... đã không còn áp dụng" khớp cả hai mệnh đề.

## q031 — ĐỀ XUẤT: OK

Gộp đúng ba ý trong Điều 17: khoản 2 "tiếp tục thực hiện các nghĩa vụ... đối với các công việc không bị ảnh hưởng bởi nội dung tranh chấp", khoản 3 về ban xử lý tranh chấp, điểm c khoản 3 "mỗi bên chịu một nửa" chi phí.

## q032 — ĐỀ XUẤT: SỬA

Điều 21 khoản 2 chỉ nói bên kia "phải đưa ra các căn cứ, dẫn chứng cụ thể để làm sáng tỏ" — không có hạn 7 ngày cho nghĩa vụ chứng cứ này. Hạn "tối đa 07 ngày" ở khoản 4 là nghĩa vụ "trả lời bằng văn bản" về chấp thuận/không chấp thuận khiếu nại, và chỉ áp cho dự án đầu tư công/PPP. Đề xuất: giữ `expected` Điều 21, sửa câu thành "...thuộc dự án đầu tư công/PPP... bên nhận khiếu nại phải trả lời bằng văn bản trong tối đa 07 ngày" (bỏ "cung cấp bằng chứng trong vòng bảy ngày").

## q129 — ĐỀ XUẤT: SỬA

Câu hỏi chung ("yêu cầu trả lời các đề xuất trong vòng 7 ngày") không phân biệt được ba điều cùng chứa mốc này: Điều 4 khoản 4 điểm b (kiến nghị/đề xuất trong quản lý thực hiện, dự án đầu tư công/PPP, "không quá 07 ngày làm việc"), Điều 21 khoản 4 (khiếu nại, 07 ngày) và Điều 22 khoản 4 điểm b (sửa đổi hợp đồng, 07 ngày làm việc) — nên không đo riêng được Điều 4. Đề xuất: thu hẹp câu bằng "trong quản lý thực hiện hợp đồng xây dựng thuộc dự án đầu tư công, dự án PPP" và "07 ngày làm việc"; giữ `expected` Điều 4.

## q130 — ĐỀ XUẤT: OK

Điều 12 khoản 2 (mức tạm ứng, bảo lãnh, thu hồi do thỏa thuận), điểm c khoản 3 (bảo lãnh "tương đương khoản tiền tạm ứng"), điểm g khoản 3 (trần 30% nên 25% hợp lệ) và điểm m khoản 3 ("thu hồi dần qua các lần thanh toán") khớp lần lượt cả ba tình tiết của clause.

## q131 — ĐỀ XUẤT: OK

Điều 16 khoản 1 điểm b gần nguyên văn: "Từ chối thực hiện hợp đồng khi bên giao thầu chưa đáp ứng đủ các điều kiện theo nội dung hợp đồng đã giao kết và quy định pháp luật có liên quan". Câu hỏi là diễn đạt lại trực tiếp, đáp án duy nhất.

## q132 — ĐỀ XUẤT: OK

Trình tự trong câu khớp Điều 22: khoản 1 điểm a (điều chỉnh "khối lượng... đơn giá"), khoản 4 điểm a (gửi văn bản đề nghị), điểm b (trả lời trong 07 ngày làm việc), điểm c ("tiến hành thương thảo... và giao kết văn bản sửa đổi hợp đồng"). Câu chưa nêu phạm vi đầu tư công/PPP của khoản 4, nhưng tổ hợp tình tiết là duy nhất thuộc Điều 22.

## q133 — ĐỀ XUẤT: OK

Điều 8 khoản 2 điểm g liệt kê phạm vi EPC: thiết kế sau thiết kế cơ sở/FEED, cung cấp vật tư thiết bị, thi công, đào tạo vận hành, chuyển giao công nghệ, vận hành thử. Không điều nào khác trong Nghị định liệt kê phạm vi EPC.

### 145/2020/NĐ-CP

## q013 — ĐỀ XUẤT: OK

Điều 87 khoản 4 giao Bộ Y tế: điểm b "Ban hành danh mục khám chuyên khoa phụ sản cho lao động nữ", điểm c "Hướng dẫn triển khai phòng vắt, trữ sữa mẹ". Câu hỏi diễn đạt lại đúng hai nhiệm vụ này trong cùng một khoản.

## q014 — ĐỀ XUẤT: OK

Điều 101 khoản 1: "Chủ tịch Ủy ban nhân dân cấp tỉnh quyết định thành lập Hội đồng trọng tài lao động", điểm b khoản 1 (thư ký chuyên trách, thường trực); khoản 4 điểm a: thư ký "thực hiện các công việc hành chính, tổ chức, hậu cần bảo đảm các hoạt động của Hội đồng". Cả hai vế câu hỏi đều nằm trong Điều 101.

## q015 — ĐỀ XUẤT: OK

Điều 84 khoản 2 điểm a (hành vi thể chất gồm "hành động, cử chỉ, tiếp xúc... mang tính tình dục"), điểm c khoản 2 (trưng bày tài liệu trực quan qua phương tiện điện tử) và khoản 3 (nơi làm việc gồm "hoạt động xã hội", "bữa ăn", "giao tiếp qua phương tiện điện tử") khớp từng tình tiết: ảnh qua mạng xã hội, đụng chạm ở tiệc tối.

## q016 — ĐỀ XUẤT: OK

Điều 22 gồm một câu duy nhất: "Chủ tịch Ủy ban nhân dân cấp tỉnh nơi doanh nghiệp đặt trụ sở chính có thẩm quyền cấp, gia hạn, cấp lại, thu hồi giấy phép đối với doanh nghiệp". Câu hỏi diễn đạt lại chủ thể ("lãnh đạo cao nhất của bộ máy hành chính ở tỉnh") và thẩm quyền này; việc nêu Long An chỉ là ví dụ của "nơi doanh nghiệp đặt trụ sở chính".

## q017 — ĐỀ XUẤT: OK

Điều 93 khoản 3 điểm a: "Ít nhất 03 tháng trước khi kết thúc thời hạn bổ nhiệm... gửi đơn đề nghị bổ nhiệm lại đến Sở Lao động - Thương binh và Xã hội"; khoản 2 điểm đ: "Thời hạn bổ nhiệm... tối đa không quá 05 năm". Hai dữ kiện (cơ quan nhận đơn, mốc 03 tháng trước khi hết 05 năm) đều có nguyên văn.

## q018 — ĐỀ XUẤT: OK

Điều 81 khoản 1: điểm a "Bố trí dành quỹ đất xây dựng nhà trẻ, lớp mẫu giáo ở nơi có nhiều lao động trong kế hoạch sử dụng đất", điểm d "tạo điều kiện thuận lợi về đất, vốn vay và thủ tục hành chính". Câu hỏi về quy hoạch mặt bằng + vốn/đất cho giáo dục mầm non ở khu đông lao động chính là hai điểm này.

## q141 — ĐỀ XUẤT: SỬA

`expected` Điều 7 chỉ áp cho "một số ngành, nghề, công việc đặc thù" (dẫn chiếu điểm d khoản 1 Điều 35, điểm d khoản 2 Điều 36 Bộ luật Lao động): khoản 1 liệt kê thành viên tổ lái tàu bay, người quản lý doanh nghiệp, thuyền viên...; khoản 2 quy định "ít nhất 120 ngày" / "ít nhất bằng một phần tư thời hạn của hợp đồng lao động đối với hợp đồng... dưới 12 tháng". Câu hiện hỏi chung "đối với từng trường hợp" mà không nêu phạm vi đặc thù, nên đáp án đầy đủ phải là thời hạn chung ở Điều 35/36 Bộ luật Lao động. Đề xuất: thêm cụm "đối với ngành, nghề, công việc đặc thù" vào câu hỏi; giữ `expected` Điều 7. Về `must_not`: hợp lý theo ngày — 45/2019/QH14 hết hiệu lực 28/02/2027 (`laws/effective/45-2019-qh14.yaml`, override `"*"`) nên tại `on_date` 2027-03-15 cả Điều 28 và 157 đều bị lọc đúng; nhưng Điều 28 "Thực hiện công việc theo hợp đồng lao động" và Điều 157 về cấp/thu hồi giấy phép lao động không phải đối thủ ngữ nghĩa về thời hạn báo trước — đề xuất thay `must_not` bằng 45/2019/QH14 Điều 35, Điều 36 (cùng hết hiệu lực 28/02/2027, là đối thủ thật về cùng chủ đề).

## q146 — ĐỀ XUẤT: SỬA

Câu hỏi khớp Điều 9 khoản 1 ("tiến hành sửa đổi, bổ sung phần của hợp đồng lao động bị tuyên bố vô hiệu cho phù hợp với thỏa ước lao động tập thể và pháp luật") và khoản 2 (xử lý quyền, nghĩa vụ, lợi ích trong giai đoạn chờ sửa đổi). `must_not` hợp lý theo ngày: 45/2019/QH14 hết 28/02/2027 như trên; 36/2005/QH11 Điều 301 hết 30/6/2027 vì corpus lấy `min` của override `"*"` (30/6/2027) và `"292-319"` (31/12/2027) (`src/retrieval/corpus.py:101`), nên tại `on_date` 2027-07-15 cả hai đều bị lọc đúng. Tuy nhiên Điều 301 là "Mức phạt vi phạm" (Chương VII), không phải đối thủ về hợp đồng vô hiệu từng phần — đề xuất thay cặp `must_not` bằng 45/2019/QH14 Điều 51 "Xử lý hợp đồng lao động vô hiệu" (cũng hết hiệu lực 28/02/2027, là đối thủ ngữ nghĩa trực tiếp). Đồng thời gắn `group = L5` (nội dung vô hiệu, README §2.1) vì đang null mà chủ đề là xử lý phần hợp đồng bị tuyên vô hiệu.

### 91/2025/QH15

## q112 — ĐỀ XUẤT: OK

Điều 29 khoản 2 gần nguyên văn câu clause: "Không được yêu cầu cung cấp hình ảnh, video chứa nội dung đầy đủ hoặc một phần giấy tờ tùy thân làm yếu tố xác thực tài khoản". Câu chưa nêu chủ thể là tổ chức cung cấp dịch vụ mạng xã hội/truyền thông trực tuyến theo mở đầu Điều 29, nhưng cụm tình tiết là duy nhất.

## q113 — ĐỀ XUẤT: SỬA

Câu gộp đối tượng nhận của Điều 15 khoản 2 điểm b ("Cung cấp cho cơ quan, tổ chức, cá nhân khác khi được chủ thể dữ liệu cá nhân đồng ý") với điều kiện và ngoại lệ của điểm a ("Cung cấp cho chủ thể dữ liệu cá nhân theo yêu cầu của chủ thể dữ liệu cá nhân... trừ trường hợp... gây tổn hại đến quốc phòng, an ninh quốc gia, trật tự, an toàn xã hội hoặc xâm phạm đến tính mạng, sức khỏe, tài sản của người khác"). Clause hiện tại ("cho đối tác XYZ khi người dùng yêu cầu, ngoại trừ... an ninh quốc gia hoặc sức khỏe") không có nguyên văn trong điều. Đề xuất: sửa thành "cung cấp dữ liệu cá nhân của người dùng cho chính người dùng khi người dùng yêu cầu" (khớp điểm a, giữ `expected` Điều 15), hoặc giữ đối tác và đổi điều kiện thành "khi được người dùng đồng ý" (khớp điểm b).

## q114 — ĐỀ XUẤT: OK

Điều 35 chỉ một câu: "Việc kiểm tra hoạt động bảo vệ dữ liệu cá nhân được thực hiện theo quy định của Luật này và theo quy định của Chính phủ". Câu hỏi diễn đạt lại gần như nguyên văn (đổi "quy định của Chính phủ" thành "chỉ thị của Chính phủ" không làm lệch đáp án duy nhất).

## q115 — ĐỀ XUẤT: OK

Điều 5 khoản 1: "Hoạt động bảo vệ dữ liệu cá nhân trên lãnh thổ nước Cộng hòa xã hội chủ nghĩa Việt Nam thực hiện theo quy định của Luật này..." — câu hỏi về áp dụng luật trên lãnh thổ Việt Nam khớp đúng khoản phạm vi này.

## q137 — ĐỀ XUẤT: OK

Điều 7 khoản 6 trong danh mục hành vi bị nghiêm cấm: "Mua, bán dữ liệu cá nhân, trừ trường hợp luật có quy định khác". Câu hỏi "có thể bán thông tin cá nhân... cho bên thứ ba không" có đáp án trực tiếp là không (trừ ngoại lệ luật định).

## q138 — ĐỀ XUẤT: OK

Tên Điều 31 trùng tiêu đề câu hỏi; khoản 3 bảo vệ dữ liệu vị trí (định vị thẻ RFID, thông báo của nền tảng di động, tùy chọn theo dõi vị trí) và khoản 4 bảo vệ sinh trắc học ("biện pháp bảo mật vật lý đối với thiết bị lưu trữ", "hạn chế quyền truy cập", thông báo khi gây thiệt hại). Tổ hợp hai loại dữ liệu chỉ xuất hiện ở điều này.

## q139 — ĐỀ XUẤT: OK

Điều 25 khoản 1 điểm c: "Phải xóa, hủy thông tin đã cung cấp của người dự tuyển trong trường hợp không tuyển dụng, trừ trường hợp có thỏa thuận khác". Câu hỏi lược ngoại lệ "thỏa thuận khác" nhưng nghĩa vụ cốt lõi (xóa khi không tuyển) khớp nguyên văn và là đáp án duy nhất.

## q140 — ĐỀ XUẤT: OK

Điều 33 khoản 2 gần nguyên văn: "chỉ định bộ phận, nhân sự đủ điều kiện năng lực bảo vệ dữ liệu cá nhân hoặc thuê tổ chức, cá nhân cung cấp dịch vụ bảo vệ dữ liệu cá nhân" — đúng lựa chọn "chỉ định nội bộ hay thuê bên ngoài" trong câu hỏi.

### 135/2025/QH15

## q001 — ĐỀ XUẤT: OK

Điều 42 khoản 2: "Hồ sơ phục vụ quản lý, sử dụng công trình xây dựng do chủ quản lý, sử dụng công trình lưu trữ trong thời gian tối thiểu bằng thời hạn sử dụng công trình theo quy định của pháp luật". Vai "tiếp nhận quản lý tòa văn phòng" ứng với chủ quản lý/sử dụng và câu hỏi hỏi đúng thời hạn lưu trữ này.

## q002 — ĐỀ XUẤT: OK

Điều 91 liệt kê 10 nội dung quản lý nhà nước về xây dựng; câu hỏi nêu đúng hai đầu danh mục: khoản 1 "Xây dựng và chỉ đạo thực hiện các chiến lược, đề án, kế hoạch...", khoản 9 "Đào tạo nguồn nhân lực tham gia hoạt động xây dựng", khoản 10 "Hợp tác quốc tế trong lĩnh vực hoạt động xây dựng".

## q003 — ĐỀ XUẤT: OK

Điều 52: nhà thầu "Lập và thực hiện các biện pháp bảo vệ môi trường... bao gồm môi trường không khí, môi trường nước, chất thải rắn, tiếng ồn" và "Bồi thường thiệt hại do làm ô nhiễm môi trường". Các thành phần bụi bẩn/nước thải/tiếng ồn và trách nhiệm đền bù trong clause đều có nguyên văn tương ứng.

## q004 — ĐỀ XUẤT: OK

Điều 58 khoản 3: trước bàn giao, nhà thầu phải giao "bản vẽ hoàn công, quy trình hướng dẫn vận hành, quy trình bảo trì công trình, danh mục các thiết bị, phụ tùng, vật tư dự trữ thay thế". Ba nhóm tài liệu trong clause (bản vẽ thực tế, chỉ dẫn bảo dưỡng, danh sách vật tư thay thế dự phòng) khớp từng mục của khoản này.

## q005 — ĐỀ XUẤT: OK

Điều 72 khoản 2: "Chủ đầu tư tự tổ chức thẩm định, phê duyệt thiết kế, dự toán xây dựng công trình tạm"; khoản 3: công trình tạm "phải được phá dỡ... khi công trình chính được đưa vào khai thác, sử dụng". Clause ("tự kiểm tra và phê duyệt bản vẽ... kinh phí", "dỡ bỏ... khi kho bãi bắt đầu vận hành") khớp cả hai nghĩa vụ.

## q006 — ĐỀ XUẤT: OK

Điều 95 khoản 8: "Công trình xây dựng khởi công trước ngày 01 tháng 7 năm 2026 thuộc đối tượng kiểm tra công tác nghiệm thu theo quy định của Luật Xây dựng số 50/2014/QH13 nhưng không thuộc đối tượng... theo quy định của Luật này thì không thực hiện việc kiểm tra công tác nghiệm thu. Chủ đầu tư có trách nhiệm... nghiệm thu hoàn thành công trình, bàn giao đưa vào khai thác, sử dụng... và chịu trách nhiệm về kết quả nghiệm thu của mình". Scenario khởi công tháng 3/2026 rơi đúng cửa sổ chuyển tiếp này.

## q145 — ĐỀ XUẤT: SỬA

Nội dung câu khớp Điều 82 (khoản 1 phân loại theo tính chất công việc từ a–i, khoản 4 nội dung hợp đồng a–o, khoản 5 hồ sơ hợp đồng và thứ tự ưu tiên), nhưng cảnh báo máy là đúng: Điều 82 hiệu lực từ 2026-07-01 trong khi `on_date` là 2026-06-15, tức `expected` bị lọc mất tại ngày của câu, còn `must_not` 210/2026/NĐ-CP Điều 1–2 cũng chưa hiệu lực (hiệu lực chung từ 01/7/2026 theo Điều 32 khoản 1 của Nghị định 210/2026) — lọc đúng thì recall luôn sai, không lọc thì "đạt", phép đo tự mâu thuẫn. Đề xuất chính: đổi `on_date` 2026-06-15 → 2026-09-15 (trùng các câu 135/2025 khác), giữ `expected` Điều 82, đồng thời bỏ `must_not` 210/2026/NĐ-CP Điều 1–2 vì từ 01/7/2026 chúng đã hiệu lực (giữ lại sẽ phạt kết quả hợp lệ theo ngày). Lý do chọn đổi ngày thay vì chuyển thành câu `must_not` thuần (`expected` rỗng): Điều 82 là vùng phủ phân loại/hồ sơ hợp đồng xây dựng chưa câu nào khác đo, và kho chưa nạp Luật Xây dựng 2014 nên tại 2026-06-15 không có điều cũ tương đương làm `expected` — dạng âm tính thuần chỉ còn đo lọc ngày; nếu muốn giữ probe âm tính đó thì thêm câu riêng `on_date` 2026-06-15, `expected` rỗng, `must_not` gồm 135/2025 Điều 82 và 210/2026 Điều 1–2. Kèm theo: sửa `style` clause → legal (câu hỏi pháp luật thuần "được phân loại... gồm những nội dung gì?", không phải đoạn điều khoản hợp đồng giả lập).

## Cảnh báo phủ

Không văn bản nào rơi xuống dưới ngưỡng ≥4 câu reviewed: 210/2026/NĐ-CP còn 9, 145/2020/NĐ-CP còn 8, 91/2025/QH15 còn 8, 135/2025/QH15 còn 7 (đều tính trước mọi sửa/xóa). Kể cả trong kịch bản xấu nhất người dùng chuyển toàn bộ 6 đề xuất SỬA thành LOẠI, mỗi văn bản vẫn còn ≥6 câu (7/6/7/6), không văn bản nào cần bổ sung câu thay thế gấp.
