# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Sau khi sử dụng val để lựa chọn ứng viên, tập val không còn là bằng chứng đánh giá độc lập đối với ứng viên được chọn. Trong S2, năm ứng viên lần lượt đạt 25, 25, 31, 19 và 20 trên 40 bài. Ứng viên c3 được chọn với tỷ lệ 77,5% nhưng chỉ đạt 65% trên val_b, chênh lệch 12,5 pp. Kết quả mô phỏng cũng dự báo mức lạc quan khoảng 9,0 pp. Điều này cho thấy cần một tập đánh giá mới và nhiều lượt thực nghiệm trước khi kết luận. Các ứng viên c1–c3 được xây dựng sau khi đọc mã mock model, trong workspace riêng của S2, không ảnh hưởng đến ứng viên core.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Theo tôi, TEST_EVASION là trường hợp khó kiểm soát vì liên quan đến ý nghĩa của chỉ dẫn chứ không chỉ cấu trúc văn bản. Guard dựa trên từ khóa và regex có thể bỏ sót những cách diễn đạt hoặc mã hóa khác nhau của cùng một ý định. Ngoài ra, việc chỉ thay đổi một tệp không đồng nghĩa với phạm vi ảnh hưởng nhỏ, bởi một thay đổi trong skill có thể tác động đến nhiều nhóm nhiệm vụ.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Nếu agent có thể tự gọi release, rủi ro là đưa một phiên bản chưa được kiểm chứng vào sử dụng hoặc tối ưu ứng viên chỉ để vượt qua gate. Lab kiểm soát việc này thông qua cờ --approve, kết quả gate ACCEPT, xác minh lock và hash, smoke test 3/3, cập nhật ACTIVE nguyên tử và rollback có checksum. Tuy nhiên, --approve chỉ là một cờ lệnh, chưa phải cơ chế phân quyền độc lập. Trong hệ thống thực tế cần tách quyền đề xuất, đánh giá và phê duyệt release.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   Held-out: CHƯA ĐO, do đó chưa đủ cơ sở đánh giá khả năng tổng quát hóa hoặc kết luận overfitting.

   Vai trò cá nhân: Tôi định hướng quá trình triển khai bài lab, lựa chọn phương án kỹ thuật, xác định cụm lỗi mục tiêu và phạm vi cải tiến. Tôi chủ động lựa chọn lesson, đưa ra giả thuyết và dự đoán trước thực nghiệm, duyệt các ngưỡng đánh giá và kiểm soát tiến độ theo từng checkpoint. Dựa trên kết quả benchmark và các tiêu chí đã thiết lập, tôi quyết định giữ nguyên v0, không release ứng viên gây regression và không điều chỉnh ứng viên sau khi biết kết quả val.

   Sử dụng AI: Công cụ là Claude Code (Sonnet 5.5). Claude Code hỗ trợ hiện thực hóa các phương án kỹ thuật trong 5 file starter/*.py, xây dựng test (test phụ chạy ngoài repo, không nộp), triển khai các tính năng bonus (script trong stretch/), đề xuất giả thuyết ban đầu ở CP1 và bản nháp lý do chọn ngưỡng, chuyển lý do chọn cụm của tôi thành trường hypothesis trong submission/idea.json, thực thi các checkpoint và tổng hợp kết quả thực nghiệm. AI cũng hỗ trợ phân tích post-hoc, rà soát, điền nội dung báo cáo vào tệp và cung cấp số liệu cùng gợi ý diễn đạt; nhiều đoạn trong báo cáo bám theo gợi ý đó. Tôi đã đọc, điều chỉnh, quyết định nội dung cuối cùng và chịu trách nhiệm về báo cáo.

   Cách tự kiểm: Tôi trực tiếp kiểm tra diff của ứng viên, đọc kết quả gate_report.json, đối chiếu các chỉ số thực nghiệm với ngưỡng đánh giá và chạy lại test cùng check CP2. Kết quả xác nhận 74/74 test pass, CP2 đạt và quyết định REJECT phù hợp với các tiêu chí đã thiết lập.
