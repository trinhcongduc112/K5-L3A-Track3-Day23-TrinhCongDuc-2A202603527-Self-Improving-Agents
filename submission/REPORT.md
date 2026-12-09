# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | Sử dụng chế độ mock, model qwen/qwen3-coder-30b-a3b-instruct, seed 2311, không gọi mạng và chi phí 0 USD. Hai phiên bản được đánh giá trong cùng điều kiện. |
| Lý do chọn ngưỡng trước val | Tôi chọn giữ ngưỡng mẫu để cân bằng giữa mức cải thiện chất lượng, khả năng kiểm soát regression và chi phí token. Việc khóa ngưỡng trước thực nghiệm giúp tránh điều chỉnh tiêu chí theo hướng có lợi cho ứng viên sau khi biết kết quả. |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không sử dụng ứng viên mẫu và không sửa tay ứng viên (used_example = false, edited_by_human = false). Tôi lựa chọn nội dung lesson và phạm vi cải tiến trước khi thực nghiệm. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | da218d5da1bdcd84d795f43aa14175b01da67ccbe87a888d9a5502d19808b0fd |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 10 pp |
| Dự đoán Δtoken | 8 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 14 / 5 / 6 / 15 |
| Hồi quy protected | 1 |
| Δpass | -2,50 pp |
| McNemar exact p | 1,0000 |
| Khoảng tin cậy 90 % | -17,50 đến 10,00 pp |
| Δtoken | 9,27 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Câu đầu tiên của lesson dựa trên quan sát 9 bài dev thuộc ba cụm chunk, dedupe và moving_average đều vượt qua test công khai nhưng bỏ sót điều kiện biên. Câu thứ hai dựa trên các bài dev-chunk-50ce085b3a, dev-chunk-5a0b7d48d0 và dev-chunk-f227677edf, trong đó agent qua test công khai (có cả ca batch cuối chưa đủ kích thước) nhưng trượt evaluator ở tag edge_empty, tức bỏ sót điều kiện biên mà issue.md yêu cầu (input rỗng, size không dương); source gốc cũng không có kiểm tra nào. Câu đầu tiên có phạm vi rộng hơn cụm mục tiêu nên có khả năng ảnh hưởng đến các họ bài khác. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | Quyết định REJECT vì vi phạm ba điều kiện: b−c = −1 không đạt ngưỡng tối thiểu 4; c = 6 vượt ngưỡng tối đa 2; có 1 bài protected bị làm hỏng trong khi ngưỡng cho phép là 0. Hai điều kiện còn lại đạt yêu cầu là token tăng 9,27% không vượt 20% và critical regression bằng 0. Giữ ACTIVE = v0 và không release v1. |
| Δpass và Δtoken: dự đoán so với đo thật | Trước thực nghiệm, dự đoán Δpass là +10 pp và Δtoken là +8%. Mức tăng pass tương ứng với kỳ vọng giải đúng thêm 4/40 bài, còn mức tăng token được ước lượng dựa trên việc chỉ bổ sung hai câu vào prompt. Kết quả thực tế là Δpass −2,5 pp và Δtoken +9,27%. Dự đoán token khá sát với số đo nhưng giả thuyết cải thiện chất lượng không được xác nhận. |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Có 5 bài được cải thiện, gồm merge_config, normalize_name, paginate, parse_ts và round_money, mỗi họ một bài. Có 6 bài bị làm hỏng, gồm 3 merge_config, 1 normalize_name và 2 paginate. Trong đó val-merge-config-47b56aaf6e là bài protected thuộc tag edge_none. Đáng chú ý, họ chunk mà lesson nhắm tới không có bài nào thay đổi kết quả. Phân tích post-hoc có AI hỗ trợ cho thấy cụm từ partial chunk không khớp partial batch trong mock model, đồng thời việc thay đổi hash cấu hình có thể gây nhiễu kết quả ở các họ khác. Phân tích này chỉ thực hiện sau khi khóa và đo ứng viên, không được sử dụng để sửa ứng viên core. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Tập val chỉ có 40 bài, mỗi họ khoảng 5 bài nên khả năng đại diện còn hạn chế. CI 90% từ −17,5 đến +10 pp chứa 0 và p = 1,0, chưa đủ bằng chứng kết luận v1 tốt hơn hoặc kém hơn có ý nghĩa thống kê. Thực nghiệm sử dụng mock tất định với một seed nên chưa đánh giá được biến động giữa nhiều lượt chạy hoặc khả năng tổng quát hóa trên model thật. Về thiên lệch khi chọn ứng viên: phần core chỉ có một ứng viên nên val không bị chọn lọc làm lệch, nhưng S2 cho thấy chọn ứng viên tốt nhất trong 5 ứng viên làm điểm val lạc quan khoảng 12,5 pp. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | CHƯA ĐO. |
| Bước tiếp theo và cách kiểm chứng | Tiếp tục giữ v0. Trong lần thực nghiệm tiếp theo, tôi sẽ thu hẹp lesson vào cụm mục tiêu, sử dụng thuật ngữ nhất quán với issue.md và loại bỏ chỉ dẫn quá chung. Thực hiện đối chứng bằng một thay đổi prompt trung tính để đo nhiễu nền, sau đó đánh giá trên tập dữ liệu mới với dự đoán và tiêu chí được xác định trước. |
