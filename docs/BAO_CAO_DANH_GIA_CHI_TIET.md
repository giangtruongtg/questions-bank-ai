# Báo cáo rà soát chi tiết — AI Question Bank (STS/STR)

**Ngày rà soát:** 29/11/2026  
**Phạm vi:** mã nguồn trong workspace, hướng dẫn chạy, giao diện, API, cấu hình và các gói ZIP đi kèm.

## 1. Kết luận điều hành

Đây là một bản demo có luồng hữu ích: nhập câu hỏi, tạo embedding tiếng Việt, cảnh báo câu gần trùng, tìm câu theo ngữ nghĩa và lọc/xếp hạng theo metadata. Bản Python kết nối PostgreSQL/pgvector là luồng duy nhất được giao diện và script chạy local nối với nhau.

Chưa nên xem đây là hệ thống sản xuất hoặc bằng chứng rằng mô hình đã đạt độ chính xác ổn định. Có hai bộ backend khác nhau cùng nằm trong workspace: Python/PostgreSQL và Java/SQLite kèm AI service Python/SQLite. Chúng dùng schema, cổng, kích thước vector, model và hợp đồng API khác nhau; giao diện hiện tại chỉ gọi bộ Python/PostgreSQL. Ngoài ra, chưa có bộ test tự động và ngưỡng tương đồng đang dựa trên thử nghiệm rất nhỏ.

**Đánh giá ngắn:** phù hợp để trình diễn/thí điểm nội bộ có người rà soát kết quả; cần chốt một kiến trúc, kiểm chứng chất lượng bằng dữ liệu có nhãn và bổ sung kiểm soát truy cập trước khi đưa ra mạng dùng chung.

## 2. Phạm vi và cách rà soát

Đã đối chiếu README, tài liệu STS/STR hiện có, frontend, script chạy local, backend Python, backend Java, AI service Python, schema SQL và cấu hình. Ba file ZIP có cấu trúc snapshot khác nhau; chúng không được script chạy hiện tại tham chiếu.

Đã chạy kiểm tra cú pháp Python bằng Python 3.14 cho `backend/app`, `ai-python/app` và `run_local.py`: **đạt**. Đây chỉ là kiểm tra cú pháp. Không có thư mục hoặc file test tự động được tìm thấy; không thực hiện kiểm thử API/DB/model end-to-end do workspace chưa có file cấu hình backend `.env` và không có harness kiểm thử. Vì vậy các trường hợp trong mục 8 là kế hoạch kiểm thử, không phải kết quả đã chạy.

## 3. Kiến trúc đang có trong mã nguồn

### Luồng demo được nối với giao diện

1. `run_local.py` phục vụ frontend tĩnh ở cổng 5500 và khởi chạy FastAPI ở cổng 8000.
2. FastAPI ở `backend/app` làm sạch/tách từ tiếng Việt bằng underthesea, tạo embedding 768 chiều với `bkai-foundation-models/vietnamese-bi-encoder`.
3. PostgreSQL lưu câu hỏi, metadata, embedding và lịch sử gợi ý trùng; pgvector tính cosine distance.
4. Frontend gửi request tới `http://<hostname>:8000/api`.

### Nhánh Java/AI riêng

`backend-java` là Spring Boot trên cổng 8080, mặc định lưu SQLite. `ai-python` là FastAPI; cấu hình Java trỏ tới `localhost:8001`, nên service cần được khởi chạy riêng ở cổng đó. AI service dùng SQLite cùng file với Java nếu được cấu hình đúng, model `paraphrase-multilingual-MiniLM-L12-v2` với embedding 384 chiều và ngưỡng 0.70. API Java dùng tên trường như `subjectCode`, `chapterName`, `bloomLevel`; frontend hiện tại dùng `subject`, `chapter`, `bloom` và gọi cổng 8000. Hai luồng không thể thay thế cho nhau chỉ bằng cách đổi cổng.

Các file ZIP nên được xem là bản đóng gói/snapshot, không phải nguồn chạy đang được `run_local.py` sử dụng. Nên ghi rõ trong README nhánh nào là bản chính thức và gỡ hoặc chuyển các bản thử nghiệm vào thư mục lưu trữ sau khi quyết định kiến trúc.

## 4. Cách chạy và sử dụng bản demo hiện tại

Theo hướng dẫn trong README, cần PostgreSQL có pgvector, Python 3.11–3.13 và kết nối mạng ở lần đầu tải model. Cú pháp đã được kiểm tra trên Python 3.14, nhưng điều đó không xác nhận các thư viện ML/database tương thích với phiên bản này.

1. Tạo database `questionbank`; cài pgvector cho đúng phiên bản PostgreSQL và chạy `CREATE EXTENSION IF NOT EXISTS vector;` trong database đó. Tài khoản kết nối cần quyền tạo bảng; nếu API không được quyền tạo extension, hãy tạo extension trước bằng tài khoản quản trị.
2. Tạo cấu hình local bằng `Copy-Item backend/.env.example backend/.env`; sửa `DATABASE_URL` thành thông tin PostgreSQL của máy. Không đưa mật khẩu thật vào Git.
3. Tạo và kích hoạt virtualenv, cài `backend/requirements.txt`.
4. Từ thư mục gốc, chạy `python run_local.py`.
5. Mở `http://localhost:5500`; tài liệu API ở `http://localhost:8000/docs`. Dừng bằng Ctrl+C.
6. Trong tab **Thêm câu hỏi**, nhập nội dung và metadata. Giao diện kiểm tra gần trùng trước khi lưu; nếu có kết quả, người dùng có thể hủy hoặc xác nhận vẫn lưu.
7. Trong tab **Tìm kiếm ngữ nghĩa**, nhập câu/cụm từ, chọn bộ lọc và chạy tìm kiếm. Môn, chương, độ khó là lọc cứng; Bloom và CLO là tín hiệu cộng điểm xếp hạng, không phải điều kiện loại kết quả.
8. Tab **Ngân hàng câu hỏi** hiển thị tối đa 500 câu gần đây; đây không phải tổng số bản ghi nếu ngân hàng vượt quá 500.

Lần đầu gọi chức năng embedding có thể chậm vì tải model. Dữ liệu lưu trong PostgreSQL nên vẫn còn sau khi tắt ứng dụng.

## 5. Dữ liệu đầu vào

### Tạo câu hỏi — `POST /api/questions`

| Trường       | Bắt buộc | Giới hạn/giá trị                  | Ghi chú                                                                            |
| ------------ | -------: | --------------------------------- | ---------------------------------------------------------------------------------- |
| `content`    |       Có | 5–20.000 ký tự                    | Văn bản câu hỏi; giữ nguyên nội dung hiển thị, bản làm sạch chỉ dùng để embedding. |
| `subject`    |       Có | 1–120 ký tự                       | Tên hoặc mã môn; dùng để giới hạn kiểm tra trùng.                                  |
| `chapter`    |       Có | 1–200 ký tự                       | Chương/chủ đề.                                                                     |
| `clo`        |       Có | 1–120 ký tự                       | Mã chuẩn đầu ra.                                                                   |
| `bloom`      |       Có | `REMEMBER`, `UNDERSTAND`, `APPLY` | Nhãn phải thuộc enum.                                                              |
| `difficulty` |       Có | `EASY`, `MEDIUM`, `HARD`          | Nhãn phải thuộc enum.                                                              |

Ví dụ payload:

~~~json
{
  "content": "Trình bày nguyên lý hoạt động của hàng đợi FIFO.",
  "subject": "CTDL",
  "chapter": "Queue",
  "clo": "CLO2",
  "bloom": "UNDERSTAND",
  "difficulty": "MEDIUM"
}
~~~

### Kiểm tra gần trùng — `POST /api/questions/duplicates`

Nhận `content` (5–20.000 ký tự), `subject` (1–120 ký tự) và `exclude_id` tùy chọn. Chỉ dò trong cùng môn. API trả về threshold và các ứng viên từ ngưỡng cấu hình trở lên.

### Tìm kiếm — `POST /api/search`

Nhận `query` (2–20.000 ký tự), các bộ lọc tùy chọn `subject`, `chapter`, `difficulty`, ưu tiên `bloom`, `clo`; `limit` từ 1–50, mặc định 10. Subject/chapter/difficulty lọc cứng. Bloom/CLO chỉ cộng điểm nếu được truyền vào.

Mã enum phải viết đúng dạng API. Hiện metadata được nhập tay; chưa có nhập CSV/XLSX hoặc kiểm tra mã môn/CLO/chương có tồn tại trong danh mục chuẩn.

## 6. Cách tính điểm hiện tại

- Embedding được chuẩn hóa; similarity là `1 - cosine_distance`, được chặn trong khoảng 0–1.
- Nhãn quan hệ: `VERY_SIMILAR` khi similarity đạt `SIMILARITY_THRESHOLD` (mặc định 0.82), `RELATED` từ 0.46, còn lại `LOW_RELATION`.
- Điểm xếp hạng: `0.70 × similarity + 0.15 × khớp Bloom + 0.15 × khớp CLO`. Khi không truyền preference, thành phần đó là 0.
- Ứng viên được lấy theo cosine distance trước với giới hạn top-k/limit, sau đó mới xếp lại bằng relevance. Do đó một kết quả khớp Bloom/CLO mạnh nhưng nằm ngoài shortlist ngữ nghĩa có thể không được xét.
- Ngưỡng 0.82/0.46 trong tài liệu dựa trên bốn cặp câu thử nghiệm. Cỡ mẫu này chỉ đủ làm điểm khởi đầu, không đủ để suy ra precision/recall trên dữ liệu thật.

## 7. Ưu điểm

- Có luồng đầu-cuối dễ trình diễn: nhập, phát hiện ứng viên trùng, tìm kiếm, lọc và xem ngân hàng.