# AI Question Bank — STS & STR

Ứng dụng thử nghiệm quản lý câu hỏi văn bản, kiểm tra câu gần trùng khi nhập (STS) và tìm/xếp hạng câu hỏi theo ý nghĩa (STR). Giai đoạn hiện tại chưa triển khai sinh đề, đăng nhập hoặc phân quyền.

## Thành phần

- `backend/`: FastAPI, xử lý văn bản tiếng Việt bằng `underthesea`, embedding bằng `bkai-foundation-models/vietnamese-bi-encoder`, API và truy vấn PostgreSQL/pgvector.
- `frontend/`: giao diện web tĩnh, nhập câu hỏi, cảnh báo câu gần trùng, tìm kiếm ngữ nghĩa và danh sách câu hỏi.
- `backend/app/models.py`: schema ứng dụng; extension `vector` và bảng được khởi tạo khi API chạy.

> Mô hình đã được chọn theo báo cáo thử nghiệm hiện có. Báo cáo chỉ có bốn cặp câu, vì vậy ngưỡng `0.82` là ngưỡng khởi đầu để thí điểm, chưa phải ngưỡng đã hiệu chỉnh trên bộ dữ liệu đại diện.

## Chuẩn dữ liệu đầu vào

Mỗi câu hỏi cần có đủ metadata được gán thủ công:

| Trường       | Bắt buộc | Định dạng                         | Ví dụ                                              |
| ------------ | -------: | --------------------------------- | -------------------------------------------------- |
| `content`    |       Có | Câu hỏi văn bản, 5–20.000 ký tự   | `Trình bày nguyên lý hoạt động của hàng đợi FIFO.` |
| `subject`    |       Có | Tên/mã môn học                    | `CTDL`                                             |
| `chapter`    |       Có | Tên chương/chủ đề                 | `Queue`                                            |
| `clo`        |       Có | Mã chuẩn đầu ra                   | `CLO2`                                             |
| `bloom`      |       Có | `REMEMBER`, `UNDERSTAND`, `APPLY` | `UNDERSTAND`                                       |
| `difficulty` |       Có | `EASY`, `MEDIUM`, `HARD`          | `MEDIUM`                                           |

Giao diện hiển thị nhãn Bloom và độ khó bằng tiếng Việt. Lưu mã chuẩn trong DB/API để tránh nhiều cách viết khác nhau. Hiện tại nhập từng câu qua giao diện; nhập hàng loạt CSV/XLSX chưa được triển khai.

Ví dụ payload tạo câu hỏi:

```json
{
  "content": "Trình bày nguyên lý hoạt động của hàng đợi FIFO.",
  "subject": "CTDL",
  "chapter": "Queue",
  "clo": "CLO2",
  "bloom": "UNDERSTAND",
  "difficulty": "MEDIUM"
}
```

## Cách xử lý STS và STR

1. Hệ thống lưu nguyên văn câu hỏi, đồng thời bỏ HTML/đánh dấu Markdown cơ bản, chuẩn hóa khoảng trắng và tách từ bằng `underthesea` trước khi embedding.
2. Sentence Transformer mã hóa văn bản thành vector 768 chiều; vector lưu trực tiếp trong PostgreSQL bằng pgvector.
3. **STS:** cosine similarity giữa câu nhập/tìm kiếm với câu đã lưu. Mặc định câu đạt `SIMILARITY_THRESHOLD=0.82` được cảnh báo là rất giống.
4. **STR:** xếp hạng có xét metadata theo công thức `0.70 × cosine + 0.15 × khớp Bloom + 0.15 × khớp CLO`. Môn/chương/độ khó có thể lọc cứng; Bloom và CLO làm tín hiệu ưu tiên khi tìm kiếm.
5. Nhãn `VERY_SIMILAR`, `RELATED`, `LOW_RELATION` dùng mốc khởi đầu 0.82 và 0.46. Các mốc này kế thừa báo cáo thử nghiệm sơ bộ; cần hiệu chỉnh khi có tập cặp đã gán nhãn đủ lớn.

Similarity score không tự xác nhận hai câu hỏi trùng về mặt sư phạm. Người biên tập cần xem câu được gợi ý và quyết định lưu hay sửa.

## Chạy local trên Windows

Yêu cầu: PostgreSQL cài trên máy, extension pgvector, Python 3.11–3.13 và kết nối mạng để tải model lần đầu. Trên Windows, pgvector phải được cài đúng phiên bản/kiến trúc khớp với PostgreSQL; hướng dẫn chính thức build từ Visual Studio C++ Build Tools và `nmake` nằm trong [pgvector README](https://github.com/pgvector/pgvector#installation-notes---windows).

1. Trong pgAdmin hoặc `psql`, tạo database tên `questionbank`. Đảm bảo extension pgvector đã cài cho PostgreSQL, sau đó chạy trong database này:

   ```sql
   CREATE EXTENSION IF NOT EXISTS vector;
   ```

   Tài khoản trong `DATABASE_URL` cần quyền kết nối database và tạo bảng; nếu API không được phép tự tạo extension, hãy chạy câu SQL trên bằng tài khoản quản trị trước.

2. Sao chép mẫu cấu hình vào backend:

   ```powershell
   Copy-Item backend/.env.example backend/.env
   ```

3. Sửa `DATABASE_URL` trong `backend/.env` theo user/password PostgreSQL local của bạn. Ví dụ:

   ```text
   DATABASE_URL=postgresql+psycopg://questionbank:YOUR_PASSWORD@localhost:5432/questionbank
   ```

   Không commit `.env` hoặc chia sẻ mật khẩu. Nếu mật khẩu có ký tự đặc biệt trong URL (như `@`, `:`, `/`), hãy URL-encode ký tự đó.

4. Tạo môi trường Python và cài dependencies:

   ```powershell
   cd backend
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   uvicorn app.main:app --reload --port 8000
   ```

5. Mở terminal khác tại thư mục gốc và phục vụ frontend tĩnh:

   ```powershell
   python -m http.server 5500 --directory frontend
   ```

6. Mở `http://localhost:5500`. Tài liệu API ở `http://localhost:8000/docs`; health check ở `http://localhost:8000/api/health`.

Lần đầu chạy API, Sentence Transformers sẽ tải model từ Hugging Face; cần kết nối mạng và đủ dung lượng đĩa. Để dừng, nhấn `Ctrl+C` trong mỗi terminal. PostgreSQL chạy như dịch vụ local và dữ liệu vẫn còn sau khi đóng API.

## API chính

- `GET /api/health` — trạng thái dịch vụ.
- `GET /api/questions?subject=CTDL` — danh sách tối đa 500 câu gần đây.
- `POST /api/questions/duplicates` — kiểm tra câu gần trùng trong cùng môn.
- `POST /api/questions` — tạo câu hỏi và embedding.
- `POST /api/search` — semantic search với lọc môn/chương/độ khó và ưu tiên Bloom/CLO.
- `GET /api/metadata` — metadata hiện có để hỗ trợ bộ chọn.

## Cấu hình

Các giá trị runtime đọc từ `backend/.env`: `DATABASE_URL`, `MODEL_NAME`, `SIMILARITY_THRESHOLD`, `TOP_K`, `FRONTEND_ORIGIN`. `.env` chứa thông tin riêng tư, không đưa lên Git.

## Hiện trạng và giới hạn

- Tính năng hiện tập trung vào nhập, cảnh báo câu gần trùng, tìm kiếm và lọc/xếp hạng STS/STR.
- Không xử lý ảnh, công thức phức tạp hoặc câu hỏi đa phương tiện.
- Chưa có nhập hàng loạt, sửa/xóa câu hỏi, đăng nhập/phân quyền, tự sinh câu hỏi hoặc sinh đề.
- Bảng được tạo tự động lúc khởi động cho bản demo; triển khai lâu dài nên bổ sung migration và backup.
- HNSW chưa bật mặc định để tránh index vector trên dữ liệu rất nhỏ; có thể bổ sung khi lượng câu hỏi và benchmark cho thấy cần thiết.
- Các endpoint embedding hiện chạy đồng bộ trong worker API; có thể mở rộng hàng đợi/batching khi tải tăng.

## Tài liệu báo cáo

Xem [Báo cáo thiết kế và triển khai STS/STR](docs/BAO_CAO_STS_STR.md) để dùng làm nền cho phần thuyết trình và nêu rõ giới hạn của benchmark.
Xem [Báo cáo rà soát chi tiết](docs/BAO_CAO_DANH_GIA_CHI_TIET.md) để biết cách sử dụng, dữ liệu đầu vào, ưu/nhược điểm, rủi ro, tình trạng kiểm thử và ma trận kiểm thử đề xuất. [Báo cáo thiết kế STS/STR](docs/BAO_CAO_STS_STR.md) mô tả thêm quy trình xử lý và công thức điểm.