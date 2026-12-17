# Đề xuất duyệt recall — Batch A (reviewer lượt đầu, chỉ đề xuất)

Phạm vi: 28 câu trong 3 phiếu `91-2015-qh13.md` (18), `54-2010-qh12.md` (5), `59-2020-qh14.md` (5), đối chiếu với nguyên văn in trong phiếu và `group`/`must_not`/`on_date`/`style` trong `queries.yaml`. Người dùng soát lại trước khi chốt duyệt.

Lưu ý tên văn bản: phiếu `59-2020-qh14.md` ghi trong file là **Luật Doanh nghiệp 2020** (59/2020/QH14), không phải Luật Đầu tư PPP — thống kê dưới tính theo văn bản trong file.

Cách kiểm: (1) mệnh đề/khoản khớp nguyên văn; (2) câu có lộ số hiệu điều hay tự chứa đáp án không — không câu nào trong batch lộ số hiệu điều trong câu hỏi; các câu clause nhúng ngưỡng/số liệu của điều khoản là thiết kế đo bình thường, không tính là lộ đáp án; (3) `on_date` — phiếu không cảnh báo câu nào ngoài hiệu lực, và Bộ luật Dân sự 2015 còn hiệu lực chưa sửa đổi (README §4) nên mọi `on_date` 2026-09-15 / 2027-03-15 / 2027-07-15 đều trong hiệu lực của điều kỳ vọng; (4) `must_not` (chỉ q142–q144 có) kiểm riêng từng câu.

## Thống kê

| Verdict | Bộ luật Dân sự 91/2015/QH13 | Luật Trọng tài thương mại 54/2010/QH12 | Luật Doanh nghiệp 59/2020/QH14 | Tổng |
|---|---|---|---|---|
| OK | 13 | 4 | 5 | **22** |
| LOẠI | 2 (q100, q142) | 0 | 0 | **2** |
| SỬA | 3 (q105, q106, q143) | 1 (q091) | 0 | **4** |
| Tổng | 18 | 5 | 5 | **28** |

## 54/2010/QH12 — Luật Trọng tài thương mại

## q087 — ĐỀ XUẤT: OK

Khớp Đ.33 nguyên văn: "thời hiệu khởi kiện theo thủ tục trọng tài là 02 năm, kể từ thời điểm quyền và lợi ích hợp pháp bị xâm phạm" — câu hỏi hỏi đúng thời hạn này, không chứa đáp án "02 năm". Style legal đúng.

## q088 — ĐỀ XUẤT: OK

Khớp Đ.21 khoản 3 "Từ chối cung cấp các thông tin liên quan đến vụ tranh chấp" và khoản 5 "Giữ bí mật nội dung vụ tranh chấp..., trừ trường hợp phải cung cấp thông tin cho cơ quan nhà nước có thẩm quyền" — đúng giả định "không có yêu cầu từ cơ quan nhà nước". Wording "có nên từ chối" hơi vụng nhưng mệnh đề rõ ràng.

## q089 — ĐỀ XUẤT: OK

Khớp Đ.32: "trong thời hạn 10 ngày, kể từ ngày nhận được đơn khởi kiện... Trung tâm trọng tài phải gửi cho bị đơn bản sao đơn khởi kiện". Câu bỏ điều kiện chứng từ tạm ứng phí và ngoại lệ thỏa thuận khác, và nội dung là thủ tục của Trung tâm hơn là điều khoản do hai bên soạn nên style clause ở mức biên — vẫn là probe clause hợp lệ, không đổi verdict.

## q090 — ĐỀ XUẤT: OK

Khớp Đ.59 khoản 1 điểm a: nguyên đơn/bị đơn cá nhân chết mà quyền, nghĩa vụ không được thừa kế thì đình chỉ. Câu dùng "tạm ngừng" thay "đình chỉ" và gắn cho "hợp đồng quy định" trong khi Đ.59 khoản 2 do Hội đồng trọng tài/Chủ tịch Trung tâm ra quyết định — lệch từ ngữ, nhưng tình huống duy nhất trỏ Đ.59 điểm a.

## q091 — ĐỀ XUẤT: SỬA

Vế nội dung khớp Đ.17: "người tiêu dùng vẫn được quyền lựa chọn Trọng tài hoặc Tòa án... Nhà cung cấp hàng hóa, dịch vụ chỉ được quyền khởi kiện tại Trọng tài nếu được người tiêu dùng chấp thuận", kể cả khi điều khoản trọng tài nằm trong điều kiện chung soạn sẵn. Chỉ sửa `group`: đang `null`, gắn **L2** — đây là mẫu điều khoản trọng tài trong hợp đồng với người tiêu dùng bị luật hạn chế hiệu lực (README §2 nhóm L2), đúng loại rủi ro hợp đồng agent phải bắt.

## 59/2020/QH14 — Luật Doanh nghiệp

## q092 — ĐỀ XUẤT: OK

Khớp Đ.54 khoản 3 câu cuối: "Trường hợp Điều lệ công ty không quy định thì Chủ tịch Hội đồng thành viên là người đại diện theo pháp luật của công ty" — đúng giả định điều lệ không quy định vị trí. Phạm vi Đ.54 là công ty TNHH hai thành viên trở lên (khoản 1), câu hỏi nói chung "Công ty ABC" nhưng điều kỳ vọng vẫn là đáp án duy nhất.

## q093 — ĐỀ XUẤT: OK

Khớp Đ.188 khoản 3 nguyên văn: "Chủ doanh nghiệp tư nhân không được đồng thời là chủ hộ kinh doanh, thành viên hợp danh của công ty hợp danh". Câu hỏi dùng "người sáng lập" thay "chủ doanh nghiệp tư nhân", không đổi ánh xạ.

## q094 — ĐỀ XUẤT: OK

Khớp Đ.147 khoản 2 điểm a (sửa đổi Điều lệ phải biểu quyết tại cuộc họp) và điểm đ (đầu tư/bán tài sản từ 35% tổng giá trị tài sản trở lên) — 40% trong câu vượt ngưỡng 35%. Câu bỏ ngoại lệ "Điều lệ không có quy định khác" nhưng vẫn trỏ duy nhất Đ.147.

## q095 — ĐỀ XUẤT: OK

Khớp Đ.117 khoản 1: cổ tức cố định "không phụ thuộc vào kết quả kinh doanh", mức cụ thể "được ghi rõ trong cổ phiếu của cổ phần ưu đãi cổ tức". Câu gọi là "chứng chỉ ưu đãi" thay vì "cổ phiếu", lệch thuật ngữ nhẹ, không đổi ánh xạ.

## q096 — ĐỀ XUẤT: OK

Khớp Đ.161 khoản 1 ("có từ 02 thành viên trở lên. Chủ tịch Ủy ban kiểm toán phải là thành viên độc lập Hội đồng quản trị") và khoản 2 ("nếu được đa số thành viên dự họp tán thành; trường hợp số phiếu ngang nhau thì quyết định cuối cùng thuộc về phía có ý kiến của Chủ tịch"). Câu lược chữ "dự họp", không đổi ánh xạ.

## 91/2015/QH13 — Bộ luật Dân sự

## q097 — ĐỀ XUẤT: OK

Khớp Đ.410 khoản 1 nguyên văn: "mỗi bên phải thực hiện nghĩa vụ của mình khi đến hạn; không được hoãn thực hiện với lý do bên kia chưa thực hiện nghĩa vụ đối với mình". Hai mốc 1/1/2024 và 15/1/2024 khớp đúng cấu trúc bên tới hạn trước không được hoãn. Style clause đúng.

## q098 — ĐỀ XUẤT: OK

Khớp Đ.679 nguyên văn duy nhất: "Quyền sở hữu trí tuệ được xác định theo pháp luật của nước nơi đối tượng quyền sở hữu trí tuệ được yêu cầu bảo hộ". Cách diễn đạt tiếng Anh hơi vòng ("when the application is filed in that nation") nhưng vẫn trỏ đúng nước yêu cầu bảo hộ; style legal đúng.

## q099 — ĐỀ XUẤT: OK

Khớp cả hai khoản Đ.449: khoản 1 bên mua "có quyền yêu cầu bên bán bồi thường thiệt hại do khuyết tật về kỹ thuật của vật gây ra trong thời hạn bảo hành"; khoản 2 "Bên bán không phải bồi thường thiệt hại nếu chứng minh được thiệt hại xảy ra do lỗi của bên mua". Câu hỏi chứa đúng cả quyền và ngoại lệ.

## q100 — ĐỀ XUẤT: LOẠI

Không khoản nào trong Đ.573 cho người tham gia quyền yêu cầu khi điều kiện dự thi bị thay đổi sau công bố: khoản 2 chỉ đặt nghĩa vụ thủ tục cho người tổ chức — "Việc thay đổi điều kiện dự thi phải được thực hiện theo cách thức đã công bố trong một thời gian hợp lý trước khi diễn ra cuộc thi" — còn quyền yêu cầu ở khoản 3 chỉ dành cho "Người đoạt giải có quyền yêu cầu người tổ chức thi trao giải thưởng đúng mức đã công bố". Câu hỏi đặt tiền đề "thay đổi điều kiện sau khi công bố → ông có quyền yêu cầu gì" không có mệnh đề tương ứng trong điều; chỉ cứu được bằng cách viết lại câu hỏi, nằm ngoài các sửa expected/on_date/must_not/group.

## q101 — ĐỀ XUẤT: OK

Khớp Đ.476 khoản 1 (giao đúng "số lượng, chất lượng, chủng loại, tình trạng, thời điểm, địa điểm đã thoả thuận") và khoản 2 ("bên thuê có thể gia hạn giao tài sản hoặc hủy bỏ hợp đồng và yêu cầu bồi thường thiệt hại" khi chậm giao). Bản tiếng Anh gần nguyên văn hai khoản; style clause đúng.

## q102 — ĐỀ XUẤT: OK

Khớp Đ.521 gần nguyên văn: "bên sử dụng dịch vụ biết nhưng không phản đối thì hợp đồng dịch vụ đương nhiên được tiếp tục thực hiện theo nội dung đã thoả thuận cho đến khi công việc được hoàn thành". Điều đơn khoản, đáp án duy nhất.

## q103 — ĐỀ XUẤT: OK

Khớp Đ.586 khoản 2 câu hai: người từ đủ mười lăm đến chưa đủ mười tám "phải bồi thường bằng tài sản của mình; nếu không đủ tài sản để bồi thường thì cha, mẹ phải bồi thường phần còn thiếu bằng tài sản của mình" — đúng tuổi 16 và giả định không có tài sản. Dạng "cha mẹ hay người giám hộ" hơi mở (giám hộ ở khoản 3), nhưng với dữ kiện đã cho đáp án nằm ở khoản 2 trong cùng điều kỳ vọng.

## q104 — ĐỀ XUẤT: OK

Khớp Đ.318 khoản 1 nguyên văn: "Trường hợp thế chấp toàn bộ bất động sản, động sản có vật phụ thì vật phụ của bất động sản, động sản đó cũng thuộc tài sản thế chấp, trừ trường hợp có thỏa thuận khác". "Entire building together with its attached equipment" dịch đúng toàn bộ bất động sản có vật phụ.

## q105 — ĐỀ XUẤT: SỬA

Vế nội dung khớp Đ.142 khoản 3 nguyên văn: "Người đã giao dịch với người không có quyền đại diện có quyền đơn phương chấm dứt thực hiện hoặc huỷ bỏ giao dịch dân sự đã xác lập và yêu cầu bồi thường thiệt hại, trừ trường hợp người đó biết hoặc phải biết về việc không có quyền đại diện mà vẫn giao dịch" — khớp giả định ABC không biết. Chỉ sửa `group`: đang `null`, gắn **L4** (Sai chủ thể/thẩm quyền — người ký không có quyền đại diện, README §2 nhóm L4), đây là rủi ro hợp đồng mẫu mực.

## q106 — ĐỀ XUẤT: SỬA

Sửa `expected` từ Đ.650 sang **91/2015/QH13 Đ.651**. Đ.650 khoản 1 chỉ liệt kê trường hợp áp dụng thừa kế theo pháp luật ("a) Không có di chúc; b) Di chúc không hợp pháp") chứ không nêu trình tự phân chia; trình tự nằm ở Đ.651 khoản 1: "Những người thừa kế theo pháp luật được quy định theo thứ tự sau đây: a) Hàng thừa kế thứ nhất gồm: vợ, chồng, cha đẻ, mẹ đẻ...". Câu hỏi hỏi "phân chia theo trình tự nào" nên Đ.651 mới đo đúng (Đ.649 định nghĩa "theo hàng thừa kế, điều kiện và trình tự" cũng có thể giữ làm expected phụ nếu muốn).

## q107 — ĐỀ XUẤT: OK

Khớp Đ.644 khoản 1: con chưa thành niên "vẫn được hưởng phần di sản bằng hai phần ba suất của một người thừa kế theo pháp luật... trong trường hợp họ không được người lập di chúc cho hưởng di sản hoặc chỉ cho hưởng phần di sản ít hơn hai phần ba suất đó". Câu diễn đạt "hai phần ba giá trị di sản" thay vì "hai phần ba suất" — gloss chưa chặt về mẫu số, nhưng đối tượng (con chưa thành niên) và tỉ lệ 2/3 vẫn trỏ duy nhất Đ.644.

## q108 — ĐỀ XUẤT: OK

Trỏ duy nhất Đ.681 khoản 2 về hình thức di chúc: "Hình thức của di chúc được xác định theo pháp luật của nước nơi di chúc được lập" và công nhận theo nước cư trú/quốc tịch/nơi có bất động sản (điểm a–c) — tình huống nêu đúng cả ba yếu tố điểm a, b, c. Câu hỏi thiếu dữ kiện "nước nơi lập di chúc" và có nhiều nước cùng thỏa khoản 2, nhưng ở cấp điều Đ.681 vẫn là đáp án tốt nhất/duy nhất cho recall.

## q109 — ĐỀ XUẤT: OK

Khớp Đ.483 nguyên văn định nghĩa thuê khoán: "bên cho thuê khoán giao tài sản cho bên thuê khoán để khai thác công dụng, hưởng hoa lợi, lợi tức thu được từ tài sản thuê khoán và bên thuê khoán có nghĩa vụ trả tiền thuê". Cụm "khai thác và thu lợi nhuận" phân biệt với thuê tài sản thông thường.

## q110 — ĐỀ XUẤT: OK

Khớp Đ.206 khoản 1 (quyền định đoạt tài sản riêng) và khoản 2: việc định đoạt "không được gây thiệt hại hoặc làm ảnh hưởng đến lợi ích quốc gia, dân tộc, lợi ích công cộng, quyền và lợi ích hợp pháp của người khác". Câu clause chứa đúng cả quyền và giới hạn.

## q111 — ĐỀ XUẤT: OK

Khớp Đ.80 "Pháp nhân được thành lập theo pháp luật Việt Nam là pháp nhân Việt Nam" — câu hỏi dùng đúng cụm "pháp nhân Việt Nam" của tiêu đề/định nghĩa. Câu mỏng vì không nêu yếu tố "thành lập theo pháp luật Việt Nam", nhưng Đ.80 vẫn là đáp án duy nhất; giữ lại được, chỉ lưu ý độ phân biệt thấp.

## q142 — ĐỀ XUẤT: LOẠI

Vế thứ nhất khớp Đ.586 khoản 2 ("Người chưa đủ mười lăm tuổi gây thiệt hại mà còn cha, mẹ thì cha, mẹ phải bồi thường toàn bộ thiệt hại"), nhưng vế thứ hai "người đủ mười tám tuổi sống chung phải cùng bồi thường" không xuất hiện trong Đ.586 (khoản 1–3 ở phiếu) và không có điều nào trong kho chứa mệnh đề sống chung cùng bồi thường cho người chưa thành niên — Đ.599 được dẫn chiếu trong khoản 2 là trường hợp trường học/bệnh viện trực tiếp quản lý, không phải người đủ 18 sống chung. Câu ghép hai mệnh đề mà điều kỳ vọng chỉ trả lời một nửa, `must_not` 45/2019/QH14 Đ.28 (chuyển địa điểm làm việc) cũng lạc chủ đề bồi thường thiệt hại; không có expected thay thế trong kho nên LOẠI thay vì SỬA.

## q143 — ĐỀ XUẤT: SỬA

Sửa `expected` từ Đ.650 sang **91/2015/QH13 Đ.651**, lý do như q106: câu hỏi "được chia... cho người thừa kế ở hàng nào" hỏi hàng/trình tự, mà Đ.650 khoản 1 điểm a chỉ nói trường hợp "Không có di chúc"; thứ tự hàng nằm ở Đ.651 khoản 1 ("được quy định theo thứ tự sau đây: a) Hàng thừa kế thứ nhất...; b) Hàng thừa kế thứ hai...; c) Hàng thừa kế thứ ba..."). `must_not` (36/2005/QH11 Đ.301; 19/2023/QH15 Đ.4) giữ nguyên được — vẫn là các điều sai chủ đề và Đ.301 còn hiệu lực tại 2027-07-15 (đến 31/12/2027) — nhưng must_not không cứu được expected sai.

## q144 — ĐỀ XUẤT: OK

Khớp Đ.644 khoản 1 gần nguyên văn: "vẫn được hưởng phần di sản bằng hai phần ba suất của một người thừa kế theo pháp luật nếu di sản được chia theo pháp luật, trong trường hợp họ không được người lập di chúc cho hưởng di sản hoặc chỉ cho hưởng phần di sản ít hơn hai phần ba suất đó". `must_not` (36/2005/QH11 Đ.314; 19/2023/QH15 Đ.28) là điều sai chủ đề ở văn bản khác nên giữ được, không gây hại phép đo.

## Cảnh báo phủ

Ngưỡng: mỗi văn bản ≥ 4 câu reviewed; Bộ luật Dân sự ≥ 15. Tính câu SỬA là reviewed sau khi áp dụng đề xuất, câu LOẠI không tính.

- **Bộ luật Dân sự 91/2015/QH13: 16/18 reviewed** (13 OK + 3 SỬA) — đạt ngưỡng ≥ 15 nhưng **sát ngưỡng, chỉ thừa 1 câu**. Nếu người dùng loại thêm từ 2 câu Bộ luật Dân sự nữa trong batch này (xuống 14) thì vỡ ngưỡng và phải bổ sung câu thay thế. Các câu biên dễ bị tranh luận nhất là q111 (định nghĩa mỏng) và q108 (nhiều nước cùng thỏa Đ.681 khoản 2) — hiện vẫn tính reviewed.
- **Luật Trọng tài thương mại 54/2010/QH12: 5/5 reviewed** (4 OK + 1 SỬA q091) — trên ngưỡng ≥ 4 kể cả khi q091 bị loại thay vì sửa group (còn 4).
- **Luật Doanh nghiệp 59/2020/QH14: 5/5 reviewed** (5 OK) — trên ngưỡng ≥ 4.
