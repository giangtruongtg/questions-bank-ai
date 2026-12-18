# README đợt hoàn thiện đầu ra sinh đề

Tài liệu này ghi lại phạm vi, luồng sử dụng, dữ liệu được lưu và cách cập nhật cho đợt hoàn thiện phần sinh đề, lịch sử mã đề, xem/in đáp án và tìm câu hỏi. Nội dung mô tả mã nguồn trong checkout hiện tại; trước khi dùng giao diện mới cần build lại container API và frontend.

## 1. Mục tiêu của đợt

Đợt này tập trung làm rõ đầu ra sau khi người dùng cấu hình ma trận:

- Chọn đề **trắc nghiệm**, **tự luận** hoặc **kết hợp** trước khi tạo batch.
- Xem lại các batch và mã đề đã lưu bằng cây lịch sử.
- Mở một mã đề để xem lại đúng bản câu hỏi đã dùng, kể cả đáp án tham khảo.
- Xem và in đề tách riêng khỏi đáp án.
- Trình bày đáp án trắc nghiệm theo lưới ngang; đáp án tự luận hiển thị đầy đủ.
- Đổi nhãn tính năng thành **Tìm câu hỏi**, giữ xếp hạng ngữ nghĩa, giới hạn tối đa 20 kết quả để hạn chế truy vấn và cho vùng kết quả cuộn.

Không cần migration CSDL cho các phần này. Nội dung và đáp án đề đã được lưu trong snapshot của mã đề; lịch sử lấy thông tin từ các bảng đang có.

## 2. Luồng người dùng

### 2.1 Chọn loại đề và tạo batch

Trong tab **Sinh đề**, chọn một trong ba loại:

1. **Trắc nghiệm và tự luận**: hiển thị số câu và ma trận của cả hai loại.
2. **Chỉ trắc nghiệm**: chỉ dùng số câu và ma trận trắc nghiệm; số câu tự luận gửi lên API bằng 0.
3. **Chỉ tự luận**: chỉ dùng số câu và ma trận tự luận; số câu trắc nghiệm gửi lên API bằng 0.

Các trường ma trận của loại không chọn được loại khỏi payload tạo đề. Mỗi loại đang chọn vẫn phải có tổng Bloom, độ khó và phân bổ ô đúng với số câu của loại đó. Đề phải có ít nhất một câu.

Sau khi kiểm tra kho, API tạo một **batch** chứa môn, năm học, đợt thi/ca thi, chính sách và ma trận đã chốt. Batch chưa phải là một mã đề; người dùng tiếp tục bấm **Sinh một mã đề** để sinh từng variant.

Nếu có câu khó và chính sách cooldown yêu cầu liên kết đợt thi, batch cần gắn với đợt thi để hệ thống xác định lịch sử sử dụng câu.

### 2.2 Xem đề vừa sinh

Sau khi sinh thành công, giao diện hiển thị bản đề và các thao tác:

- **Xem đề**: nội dung câu hỏi, thứ tự câu, lựa chọn trắc nghiệm và thông tin mã đề.
- **Xem đáp án**: đáp án trắc nghiệm và đáp án/gợi ý tham khảo cho câu tự luận.
- **In đề / Lưu PDF**: chỉ in phần đề.
- **In đáp án / Lưu PDF**: chỉ in phần đáp án.

Trạng thái phát hành vẫn hiển thị cùng các thao tác vòng đời hiện tại. Tài liệu này không thay đổi quy tắc phát hành hoặc hủy bản nháp.

### 2.3 Mở lịch sử mã đề

Mục **Lịch sử mã đề** trong thanh điều hướng bên trái có bộ lọc môn học, năm học, đợt thi và tìm nhanh theo mã đề/ca thi. Cây lịch sử đặt năm học trước tên đợt để phân biệt các đợt lặp lại qua từng năm:

```text
Môn học
└── Năm học 2026–2027
    └── Cuối kỳ 1 · ngày thi
        └── Lần tạo · ngày giờ / ca thi
            └── Mã đề 001, 002, ...
```

Mỗi mã đề cho biết số câu và trạng thái. Bấm vào mã đề để tải riêng snapshot đã lưu, xem nội dung đề hoặc đáp án, rồi in từng phần. Batch chưa có variant vẫn xuất hiện khi không dùng từ khóa tìm kiếm, để người dùng nhận ra lần tạo chưa sinh mã thành công. Cây có vùng cuộn; trên màn hình hẹp, danh sách và chi tiết xếp dọc.

### 2.4 In đáp án

- Trắc nghiệm được xếp thành 20 cột; đề 40 câu sẽ thành hai hàng, ví dụ `1. A` đến `20. D` ở hàng đầu và `21...40` ở hàng tiếp theo.
- Bản in đáp án được đặt khổ A4 ngang để lưới dễ đọc.
- Đáp án tự luận nằm dưới phần trắc nghiệm (nếu có), mỗi câu hiển thị nội dung tham khảo đầy đủ theo snapshot.
- Đề chỉ trắc nghiệm không tạo mục tự luận; đề chỉ tự luận không tạo lưới trắc nghiệm.
- Lệnh in dùng hộp thoại in của trình duyệt. Có thể chọn máy in hoặc **Save as PDF**.

Đáp án trong hệ thống là đáp án tham khảo được lưu cùng câu hỏi tại thời điểm sinh đề. Người biên soạn nên rà lại nội dung trước khi phát hành chính thức.

### 2.5 Tìm và in câu hỏi

Tab **Tìm câu hỏi** vẫn tìm theo ý nghĩa câu nhập và hỗ trợ lọc môn, chương, CLO, Bloom, độ khó. API chỉ trả tối đa 20 câu xếp hạng cao nhất; giao diện hiển thị các kết quả trong khung cuộn. Nút **In danh sách** in toàn bộ kết quả của lần tìm hiện tại (tối đa 20 câu), kèm từ khóa và các bộ lọc đã dùng.

Đây là tìm kiếm xếp hạng ngữ nghĩa, không phải truy vấn liệt kê toàn bộ câu khớp chính xác theo chuỗi. Giới hạn 20 được áp dụng cả ở client và schema API.

## 3. Dữ liệu và quan hệ CSDL

Các phần đầu ra tận dụng các bảng hiện hữu:

| Bảng | Vai trò trong luồng sinh đề |
|---|---|
| `exam_sessions` | Đợt thi cấp môn/năm học; batch có thể liên kết để kiểm tra cooldown. |
| `exam_batches` | Cấu hình lần tạo: môn, năm học, ma trận/blueprint, ngày thi, ca và chính sách. |
| `exam_variants` | Một mã đề cụ thể; lưu `code`, trạng thái và `question_snapshot` dạng JSON. |
| `exam_variant_questions` | Liên kết variant với câu hỏi gốc, số thứ tự, loại câu và metadata. |
| `questions` | Nội dung câu hỏi gốc và đáp án tham khảo. |
| `question_options` | Các phương án của câu trắc nghiệm. |

`question_snapshot` giữ bản chụp nội dung, lựa chọn và đáp án được dùng tại thời điểm sinh. Vì vậy khi câu hỏi gốc được chỉnh sửa về sau, mã đề cũ vẫn có thể được mở lại theo nội dung đã lưu. `exam_variant_questions` phục vụ tra cứu/kiểm soát sử dụng, còn snapshot là nguồn để dựng lại bản đề chính xác.

Lịch sử dạng cây được tổng hợp từ `exam_batches`, `exam_sessions`, `subjects` và `exam_variants`; chi tiết từng mã đề tải riêng khi người dùng bấm vào mã. Endpoint danh sách chỉ lấy các cột tóm tắt và số câu, không tải toàn bộ snapshot của mọi mã đề.

## 4. API liên quan

| Phương thức và đường dẫn | Mục đích |
|---|---|
| `POST /api/exams/matrix/propose` | Đề xuất ma trận và kiểm tra tồn kho cho từng loại câu. |
| `POST /api/exams/batches` | Lưu batch cùng kế hoạch trắc nghiệm/tự luận. |
| `POST /api/exams/batches/{batch_id}/variants` | Sinh một mã đề và lưu snapshot. |
| `GET /api/exams/history` | Lấy danh sách batch và thông tin tóm tắt các mã đề để dựng cây lịch sử. |
| `GET /api/exams/batches/{batch_id}` | Lấy thông tin một batch và các mã đề thuộc batch. |
| `GET /api/exams/variants/{variant_id}` | Lấy thông tin và câu hỏi của một mã đề. |
| `GET /api/exams/variants/{variant_id}?include_answer_key=true` | Lấy thêm đáp án trắc nghiệm/tự luận cho màn hình lịch sử. |
| `POST /api/search` | Tìm ngữ nghĩa, tối đa 20 kết quả mỗi lần gọi. |

API lấy một mã đề trả thông tin môn, năm học, đợt thi, ngày/ca thi, thời lượng, tổng điểm, thời điểm tạo, trạng thái và danh sách câu. Khi `include_answer_key=true`, mỗi câu có trường `answer` trong `answer_key`.

## 5. Lỗi sinh đề đã xử lý trong đợt

Log trước đó ghi nhận API nhận `POST /api/exams/batches/{id}/variants` nhưng trả `500` tại:

```text
solver.parameters.random_seed = seed
TypeError ... Invoked with ... 3123131917
```

Giá trị seed có thể vượt phạm vi số nguyên 32 bit có dấu của OR-Tools. Phần gọi solver hiện đưa seed về phạm vi hợp lệ trước khi gán. Ngoài ra, các đường tạo batch được chỉnh dùng `ExamBatch.id` đúng theo model thay vì truy cập thuộc tính `batch_id` không có trên model.

Thông báo frontend “Không liên lạc được với API” trước đây che nguyên nhân 500/CORS; khi gặp lại lỗi sinh đề, cần đối chiếu log API tại đúng thời điểm bấm.

## 6. Build lại sau khi cập nhật mã

Chạy tại thư mục gốc project:

```powershell
docker compose up -d --build api frontend
docker compose ps
```

Sau khi build, tải lại trình duyệt bằng `Ctrl+F5`. Theo dõi API khi thao tác:

```powershell
docker compose logs -f api
```

Khi bấm sinh mã đề, log thường có `OPTIONS` rồi `POST /api/exams/batches/{id}/variants`. Sinh thành công trả `201`; nếu lỗi, gửi phần log từ dòng `POST` đến cuối traceback.

Build lại API/frontend không xóa dữ liệu PostgreSQL. Tránh chạy `docker compose down -v` nếu muốn giữ database demo, vì `-v` xóa volume dữ liệu.

## 7. Checklist nghiệm thu thủ công

Checklist này là hướng dẫn để chạy sau khi build; các mục chưa được xác nhận trong lúc viết tài liệu.

- [ ] Chọn “Chỉ trắc nghiệm”, tạo batch và sinh mã: đề không có câu tự luận.
- [ ] Chọn “Chỉ tự luận”, tạo batch và sinh mã: đề không có câu trắc nghiệm.
- [ ] Chọn “Trắc nghiệm và tự luận”: đề có cả hai theo số lượng đã cấu hình.
- [ ] Vào **Lịch sử mã đề**, mở đúng môn/đợt/batch và bấm mã đã sinh.
- [ ] Mở lại mã đề cũ sau khi chuyển tab hoặc tải lại trang; nội dung và đáp án khớp snapshot.
- [ ] In đề: bản in không có đáp án.
- [ ] In đáp án: bản in không có nội dung đề; với 40 câu trắc nghiệm, lưới có hai hàng 20 câu; đáp án tự luận vẫn đọc đủ.
- [ ] Tìm câu hỏi, xác nhận tối đa 20 kết quả, vùng cuộn hoạt động và bản in có từ khóa/bộ lọc.
- [ ] Gọi API history và variant không tạo/sửa dữ liệu đề.

## 8. Phạm vi và giới hạn hiện tại

- Tìm kiếm chỉ hiển thị/in tối đa 20 kết quả mỗi lần tìm; chưa có phân trang tiếp theo cho tập xếp hạng lớn hơn.
- Lịch sử tải toàn bộ batch để dựng cây; câu hỏi/snapshot chi tiết chỉ tải cho mã được chọn. Nếu lịch sử tăng rất lớn, cần bổ sung lọc và phân trang cấp batch.
- In dùng trình duyệt, chưa tạo file PDF phía server.
- Đáp án tự luận là đáp án tham khảo; chưa có màn hình biên tập đáp án riêng cho từng variant.
- README này không thay thế quy tắc nghiệp vụ trùng câu, cooldown hoặc quy trình phát hành đã nêu trong README chính.
- Chưa chạy kiểm thử tự động cho các thay đổi của đợt này.
