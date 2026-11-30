# Báo cáo thiết kế và triển khai: AI Question Bank với STS/STR

## 1. Bối cảnh và mục tiêu

Ngân hàng câu hỏi thường được cập nhật thủ công, khiến giảng viên khó phát hiện câu trùng ý khi cách diễn đạt khác nhau và khó tìm lại câu theo nội dung cần dùng. Dự án xây một ứng dụng hỗ trợ quản lý câu hỏi văn bản, phát hiện câu gần trùng và truy hồi câu hỏi theo ngữ nghĩa. Hệ thống đưa ra điểm và câu gợi ý; quyết định chuyên môn cuối cùng vẫn thuộc người biên tập.

Giai đoạn này hoàn thiện hai nhóm tính năng:

- **STS (Semantic Textual Similarity):** ước lượng mức giống nhau về ngữ nghĩa giữa hai câu hỏi.
- **STR (Semantic Textual Relatedness):** truy hồi và xếp hạng câu hỏi liên quan đến truy vấn, có thể sử dụng metadata học thuật làm tín hiệu bổ trợ.

Sinh đề, sinh câu hỏi, xác thực người dùng và phân quyền nằm ngoài phạm vi hiện tại.

## 2. Dữ liệu và metadata

Mỗi bản ghi có nội dung câu hỏi, môn học, chương, CLO, mức Bloom và độ khó. Metadata được người nhập gán thủ công để giữ trách nhiệm đánh giá ở phía chuyên gia, thay vì tự động suy đoán nhãn từ mô hình.

Mức Bloom gồm Nhận biết (`REMEMBER`), Thông hiểu (`UNDERSTAND`) và Vận dụng (`APPLY`). Độ khó gồm Dễ, Trung bình và Khó. Hệ thống giữ cả nội dung gốc và nội dung đã làm sạch/tách từ; embedding gắn với tên model để có thể truy vết cấu hình.

## 3. Kiến trúc

- **Frontend:** trang web tĩnh responsive, gồm nhập câu hỏi, cảnh báo gần trùng, tìm kiếm ngữ nghĩa và danh sách ngân hàng.
- **Backend:** FastAPI cung cấp REST API, kiểm tra payload, tiền xử lý, sinh embedding, truy vấn vector và tính điểm xếp hạng.
- **Database:** PostgreSQL 16 với extension pgvector; metadata, nội dung, vector và log kiểm tra trùng được lưu tập trung.
- **Cấu hình:** URL DB, model, ngưỡng và CORS đặt qua `backend/.env`; PostgreSQL, API và web server được chạy trực tiếp trên máy.

## 4. Quy trình xử lý

1. Người dùng nhập câu hỏi và metadata.
2. API làm sạch HTML/Markdown cơ bản, chuẩn hóa khoảng trắng và tách từ tiếng Việt bằng `underthesea`.
3. Mô hình `bkai-foundation-models/vietnamese-bi-encoder` tạo embedding 768 chiều đã chuẩn hóa.
4. pgvector tính cosine distance trên các vector trong phạm vi môn học (đối với kiểm tra gần trùng) hoặc phạm vi lọc truy vấn (đối với tìm kiếm).
5. API trả về câu phù hợp, điểm STS, điểm STR, nhãn quan hệ và metadata để người dùng rà soát.

## 5. Công thức và ngưỡng ban đầu

Vì model trả vector chuẩn hóa, cosine similarity được biểu diễn bằng `1 - cosine_distance`.

- `similarity ≥ 0.82`: `VERY_SIMILAR`, cần rà soát khi nhập câu mới.
- `0.46 ≤ similarity < 0.82`: `RELATED`.
- `similarity < 0.46`: `LOW_RELATION`.
- Điểm STR hiện tại: `0.70 × similarity + 0.15 × bloom_match + 0.15 × clo_match`. Khi không cung cấp Bloom hoặc CLO làm tín hiệu ưu tiên, thành phần đó bằng 0.

Các giá trị trên lấy từ báo cáo thử nghiệm sơ bộ của dự án: bốn cặp câu thuộc hai nhóm Trùng và Liên quan. Mẫu quá nhỏ để chứng minh ngưỡng tổng quát. Do đó cấu hình được đặt trong `.env`, cần được đánh giá lại trên tập câu hỏi thực tế có nhãn.

## 6. Giao diện và API

Giao diện hiện có ba màn hình: nhập câu hỏi, tìm kiếm ngữ nghĩa, và xem ngân hàng. Màn hình nhập gọi API kiểm tra câu gần trùng trước, hiển thị các gợi ý và yêu cầu xác nhận nếu vẫn muốn lưu câu có điểm cao. Màn hình tìm kiếm hỗ trợ lọc môn/chương/độ khó và tín hiệu ưu tiên Bloom/CLO.

API chính gồm `POST /api/questions`, `POST /api/questions/duplicates`, `POST /api/search`, `GET /api/questions`, `GET /api/metadata` và `GET /api/health`.

## 7. Bảo mật và vận hành

Thông tin kết nối DB và mật khẩu được đọc từ `backend/.env`, không ghi trực tiếp vào mã nguồn. CORS được cấu hình theo nguồn frontend. PostgreSQL chạy như dịch vụ local, dữ liệu được giữ trong thư mục dữ liệu của PostgreSQL. Bản hiện tại chưa có xác thực/ủy quyền; chỉ nên chạy trong môi trường demo/nội bộ được kiểm soát cho đến khi bổ sung đăng nhập, phân quyền, giới hạn truy cập và chiến lược backup phù hợp.

## 8. Đánh giá cần thực hiện

Trước khi đưa ra kết luận nghiên cứu, cần tạo tập truy hồi có nhãn thủ công và chia tập hiệu chỉnh/đánh giá. Theo dõi Precision@k, Recall@k, F1, MRR, nDCG, false positive của cảnh báo trùng, thời gian phản hồi và đánh giá giảng viên. Tập cặp cần có ví dụ trùng ý, liên quan cùng chủ đề nhưng khác yêu cầu, và không liên quan; phân tầng theo môn, chương, Bloom và độ khó. Không dùng các kết quả bốn cặp hiện tại làm bằng chứng đủ mạnh cho hiệu quả tổng quát.

## 9. Giới hạn và hướng mở rộng

- Hiện chỉ tối ưu câu hỏi dạng văn bản; không hỗ trợ hình, công thức phức tạp hay đa phương tiện.
- Chưa có nhập file hàng loạt, cập nhật/xóa câu hỏi, audit chỉnh sửa hoặc migration chuyên dụng.
- Với dữ liệu lớn hơn, cần đo benchmark pgvector, thêm HNSW khi phù hợp, và đánh giá batching/worker bất đồng bộ.
- Ngưỡng cosine và trọng số metadata nên được hiệu chỉnh dựa trên dữ liệu gán nhãn, không chỉ bằng ví dụ minh họa.

## 10. Kết luận

Bản triển khai tạo nền tảng end-to-end cho hai luồng STS/STR với API Python, giao diện riêng và lưu trữ vector PostgreSQL/pgvector. Giá trị chính ở giai đoạn này là đưa quy trình nhập, phát hiện gần trùng và truy hồi ngữ nghĩa vào một ứng dụng có thể chạy thử. Độ chính xác thực tế cần được xác nhận qua bộ đánh giá lớn hơn và phản hồi chuyên gia trước khi tuyên bố mô hình/ngưỡng đã ổn định.
