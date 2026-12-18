# Báo cáo thay đổi: Hoàn thiện sinh đề và tra cứu câu hỏi

## Tóm tắt

Đợt cập nhật hoàn thiện quy trình tạo mã đề từ ma trận, cải thiện cách tìm kiếm câu hỏi dài và bổ sung màn hình tra cứu lịch sử mã đề. Nội dung câu hỏi và đáp án được giữ theo bản chụp tại thời điểm sinh để các mã đề cũ có thể mở lại chính xác.

## Nội dung cập nhật

### Sinh đề theo ma trận

- Hỗ trợ đề trắc nghiệm, tự luận hoặc kết hợp.
- Phân bổ câu theo chương, Bloom và độ khó; kiểm tra các tổng và lượng câu khả dụng trước khi tạo đề.
- Hiển thị ô ma trận thiếu câu cùng số lượng cần, số lượng có thể dùng và các giới hạn đang áp dụng.
- Áp dụng quy tắc câu dùng chung giữa các mã đề, nhóm câu trùng nội dung và thời gian chờ sử dụng lại câu khó theo đợt thi.
- Lưu cấu hình tạo đề và trạng thái của từng mã đề nháp, đã phát hành hoặc đã hủy.

### Lưu và xem lại đề

- Mỗi mã đề lưu snapshot của nội dung câu hỏi, lựa chọn và đáp án tham khảo tại thời điểm tạo.
- Lịch sử có bộ lọc môn học, năm học, đợt thi và tìm nhanh theo mã đề hoặc ca thi.
- Cây lịch sử sắp theo môn, năm học, đợt thi và lần tạo; năm học được đặt trước tên đợt để phân biệt các kỳ thi lặp lại hằng năm.
- Khi chọn mã đề, giao diện tải riêng nội dung chi tiết; danh sách câu hỏi có vùng cuộn độc lập.
- Hỗ trợ xem và in riêng đề hoặc đáp án. Đáp án trắc nghiệm được dàn theo lưới; đáp án tự luận hiển thị nội dung tham khảo.

### Câu hỏi dài và tìm kiếm

- Giữ nội dung câu hỏi nguyên vẹn và tạo embedding cho từng đoạn theo giới hạn tokenizer của model.
- Tìm kiếm và kiểm tra trùng sử dụng độ phủ ngữ nghĩa theo các đoạn, giúp câu dài vẫn có thể được truy hồi khi chỉ một phần nội dung phù hợp.
- Giới hạn tìm kiếm ngữ nghĩa ở 20 kết quả mỗi lần; danh sách câu hỏi trong ngân hàng được phân trang.

## Dữ liệu được lưu

Dữ liệu sử dụng các bảng embedding theo đoạn và các bảng phiên thi, batch đề, mã đề, liên kết câu hỏi trong mã đề. Snapshot của mã đề lưu riêng khỏi nội dung câu hỏi hiện hành, nhờ vậy chỉnh sửa câu hỏi gốc không làm thay đổi đề đã sinh trước đó.

## Phạm vi và giới hạn

- Đợt này chưa bổ sung thao tác xóa toàn bộ lịch sử hoặc mở vòng sử dụng câu hỏi mới.
- Ứng dụng hiện chưa có đăng nhập và phân quyền; các thao tác phát hành hoặc mở khóa câu hỏi chưa được bảo vệ bằng vai trò người dùng.
- Tìm kiếm chỉ trả tối đa 20 kết quả cho mỗi truy vấn; chưa có phân trang tiếp trên tập kết quả ngữ nghĩa.
- Chưa có xác nhận kiểm thử tự động cho toàn bộ thay đổi của đợt này.
