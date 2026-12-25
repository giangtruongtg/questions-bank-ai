# LMS Question Bank

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL%2016-4169E1?logo=postgresql&logoColor=white)
![pgvector](https://img.shields.io/badge/Vector%20Search-pgvector-4B6F44)
![Docker Compose](https://img.shields.io/badge/Deployment-Docker%20Compose-2496ED?logo=docker&logoColor=white)

Ứng dụng thử nghiệm hỗ trợ giảng viên quản lý và tái sử dụng ngân hàng câu hỏi. Hệ thống phát hiện câu hỏi gần trùng về ngữ nghĩa trước khi lưu, đồng thời hỗ trợ truy xuất câu hỏi theo nội dung và metadata học thuật.

Các kết quả similarity và thứ hạng được dùng để hỗ trợ rà soát. Giảng viên vẫn là người đánh giá mức độ trùng lặp và quyết định câu hỏi có phù hợp với mục tiêu học tập hay không.

## Chức năng

- Quản lý môn học và hai loại câu hỏi: trắc nghiệm A–D, tự luận có đáp án tham khảo.
- Cho phép để trống chương, CLO, Bloom và độ khó để bổ sung sau.
- Cảnh báo câu gần trùng trong cùng môn học.
- Tìm kiếm ngữ nghĩa, lọc theo môn/chương/độ khó và ưu tiên kết quả theo CLO/Bloom.
- Nhập hàng loạt câu hỏi từ Excel qua bước xem trước, kiểm tra lỗi và xác nhận trước khi lưu.
- Lưu vector embedding trong PostgreSQL bằng extension pgvector.
- Sinh mã đề từ ma trận chương × Bloom × độ khó, kiểm tra tồn kho và giới hạn câu dùng chung.
- Theo dõi mã đề nháp/đã phát hành/đã hủy và thời gian chờ sử dụng lại câu khó.

## Quy tắc sinh đề

- Bloom và độ khó là hai chiều độc lập; ma trận lưu cố định từng ô chương × Bloom × độ khó. Người tạo đề có thể sửa số câu từng ô, nhưng các tổng theo chương, Bloom và độ khó phải tiếp tục khớp.
- Khi thiếu câu ở một ô, hệ thống báo số cần, số còn dùng được và phần đang bị chặn bởi cùng ca/đợt hoặc cooldown. Hệ thống không tự mượn câu từ ô gần đó.
- Khi tạo đề, câu trùng được gộp theo nội dung chính xác, liên kết `based_on` hoặc clone group đã lưu; điểm embedding chưa tự động gộp câu gần nghĩa.
- Cùng ca: câu dễ dùng trong ngân sách `K`, câu vừa trong `K/2`, câu khó không lặp; tổng câu chung vẫn phải dưới ngưỡng khác biệt tối thiểu. Giữa các đợt, câu khó được mở lại sau số đợt đã phát hành trong cấu hình cooldown.
- Mỗi đợt lưu bản chụp chính sách áp dụng lúc tạo. Chỉ mã đã phát hành mới tính vào cooldown giữa các đợt; bản nháp cùng ca/đợt vẫn ngăn lặp câu trong bộ đề đang soạn.
- Nếu ma trận có câu khó và cooldown đang bật, cần liên kết hoặc tạo đợt thi; nếu không, hệ thống không thể xác định lịch sử các đợt để kiểm tra lượt dùng lại.

## Kiến trúc xử lý

1. Backend chuẩn hóa nội dung và tách từ tiếng Việt bằng `underthesea`.
2. Model `bkai-foundation-models/vietnamese-bi-encoder` tạo embedding 768 chiều. Nội dung vượt giới hạn đầu vào được chia theo tokenizer của model.
3. pgvector lưu từng vector đoạn gắn với câu hỏi. Phát hiện trùng so độ phủ theo hai chiều giữa các đoạn; tìm kiếm dùng độ phủ từ truy vấn để vẫn tìm được câu dài khi chỉ một đoạn phù hợp. Vector gộp cũ được giữ làm đường tương thích cho câu chưa backfill.
4. STS biểu thị độ tương đồng ngữ nghĩa. Với câu dài, STS là điểm độ phủ theo đoạn; với câu ngắn, nó gần cosine similarity. STR kết hợp STS với mức khớp Bloom và CLO:

   `STR = 0.70 × cosine + 0.15 × Bloom + 0.15 × CLO`

Môn học, chương và độ khó được dùng làm điều kiện lọc. Ngưỡng cảnh báo mặc định là `0.82`; đây là giá trị khởi đầu từ thử nghiệm quy mô nhỏ, chưa được hiệu chỉnh trên bộ dữ liệu đại diện.

## CSDL theo từng trường

Mỗi trường triển khai một instance ứng dụng riêng và cấu hình `DATABASE_URL` tới PostgreSQL do trường quản lý. Schema và câu hỏi của các trường vì vậy nằm trong các database riêng. Repo cũng có chế độ demo với PostgreSQL trong Docker để clone về chạy thử; dữ liệu demo không tự động được chép vào database của trường.

Thiết kế này giả định mỗi trường có deployment riêng. Nếu sau này một deployment phục vụ nhiều trường, cần bổ sung cơ chế phân tách tenant và kiểm soát quyền truy cập; chỉ đổi `DATABASE_URL` không tạo ra cách ly tenant trong một deployment dùng chung.

## Công nghệ

- **Backend:** Python, FastAPI, SQLAlchemy
- **Embedding:** Sentence Transformers và `bkai-foundation-models/vietnamese-bi-encoder`
- **Database:** PostgreSQL 16, pgvector
- **Frontend:** HTML, CSS, JavaScript
- **Triển khai:** Docker Compose
- **Auth Service:** Java 21, Spring Boot, Spring Security, Nimbus JOSE+JWT (RS256)

## Cấu trúc dự án

```text
questions-bank-ai/
├── backend/
│   ├── app/                 # API, cấu hình, schema, model và xử lý văn bản
│   ├── data/
│   │   └── test_questions.json
│   ├── Dockerfile
│   ├── requirements.txt
│   └── seed_questions.py
├── docs/
│   ├── BAO_CAO_DANH_GIA_CHI_TIET.md
│   └── BAO_CAO_STS_STR.md
├── frontend/
├── .dockerignore
├── .env.example
├── docker-compose.yml
├── docker-compose.school.yml
└── README.md
```

## Triển khai bằng Docker Compose

### Yêu cầu

- Docker Desktop hoặc Docker Engine cùng Docker Compose.
- Kết nối Internet trong lần tải image, dependencies và model đầu tiên.

### Khởi chạy

```bash
git clone https://github.com/giangtruongtg/questions-bank-ai.git
cd questions-bank-ai
```

Tạo `.env` ở thư mục gốc từ file mẫu:

```powershell
Copy-Item .env.example .env
```

Mở `.env`, thay `POSTGRES_PASSWORD` bằng mật khẩu demo riêng (nên dùng chữ, số, `_` hoặc `-` để URL kết nối không cần escape), rồi khởi chạy:

```bash
docker compose up -d --build
docker compose ps
```

Lệnh trên chạy chế độ demo: API kết nối PostgreSQL trong Compose qua hostname nội bộ `db:5432`. Cổng `5433` chỉ để máy Windows hoặc công cụ quản trị kết nối vào database demo; API không dùng cổng này. Nếu cổng `5433` đang được sử dụng, đổi `POSTGRES_HOST_PORT` trong `.env`.

Compose mặc định luôn dùng database demo `db`; nó không dùng `DATABASE_URL` để chuyển API sang PostgreSQL Windows hoặc database trường. Muốn dùng CSDL có sẵn, hãy dùng `docker-compose.school.yml` và cấu hình `DATABASE_URL` theo phần bên dưới.

Giao diện và tài liệu API có tại:

- **Frontend:** [http://localhost:5500](http://localhost:5500)
- **API docs:** [http://localhost:8000/docs](http://localhost:8000/docs)
- **Health check:** [http://localhost:8000/api/health](http://localhost:8000/api/health)

Model được tải khi có thao tác đầu tiên cần tạo embedding. Model cache và database demo được lưu trong Docker volumes.

### Dữ liệu demo

Repo chỉ hỗ trợ **một bộ dữ liệu demo chính thức**: `backend/data/test_questions.json`, nạp bằng script bên dưới. File gồm 24 câu hỏi và 5 bản ghi minh họa lịch sử kiểm tra trùng. Script tự tạo môn còn thiếu, tính lại embedding theo model hiện tại, ánh xạ lịch sử sang ID câu hỏi mới và bỏ qua bản ghi đã có khi chạy lại.

```powershell
docker compose exec api python /app/seed_questions.py
```

Lần đầu chạy cần Internet để tải model embedding. Không cần nạp dữ liệu demo để khởi động ứng dụng. Chỉ chạy lệnh này trên database demo; không chạy khi API đang trỏ tới CSDL thật của trường.

### Dừng dịch vụ

```bash
docker compose down
```

Lệnh trên giữ dữ liệu trong volumes. Để xóa cả database và model cache:

```bash
docker compose down -v
```

Khi dùng `docker-compose.yml` mặc định, `docker compose down -v` xóa volume `postgres_data` và toàn bộ dữ liệu trong PostgreSQL demo, cùng model cache. Nếu 94 câu của bạn đang nằm trong PostgreSQL Docker này thì chúng cũng bị xóa. Lệnh này **không xóa** dữ liệu trong PostgreSQL cài trực tiếp trên Windows hoặc database bên ngoài.

Khi dùng `docker-compose.school.yml`, API kết nối tới `DATABASE_URL` bên ngoài và không có service PostgreSQL trong Compose. `docker compose -f docker-compose.school.yml down -v` không xóa database bên ngoài; nó chỉ xóa volume model cache của Compose.

## Triển khai dùng CSDL của trường

Chế độ này dành cho trường đã có PostgreSQL/pgvector. Compose trường không tạo database demo; API kết nối trực tiếp tới database do trường cấp.

1. Tạo `.env` từ `.env.example` nếu chưa có.
2. Điền `DATABASE_URL` của CSDL trường. Với máy chủ CSDL có hostname riêng trong mạng trường, ví dụ:

   ```env
   DATABASE_URL=postgresql+psycopg://USER:PASSWORD@db-host.example.edu:5432/questionbank
   ```

   Nếu PostgreSQL cài trực tiếp trên cùng máy Windows đang chạy Docker Desktop, dùng `host.docker.internal`, không dùng `localhost` hay chữ `HOST`:

   ```env
   DATABASE_URL=postgresql+psycopg://postgres:MAT_KHAU_THAT@host.docker.internal:5432/questionbank
   ```

   Thay `MAT_KHAU_THAT` và `questionbank` bằng thông tin thật. `host.docker.internal` là tên máy Windows mà container Docker Desktop có thể truy cập.

3. Đảm bảo máy Docker truy cập được hostname/cổng CSDL, database đã được tạo, PostgreSQL có pgvector và tài khoản có quyền tạo extension/bảng cần thiết. Nếu kết nối tới PostgreSQL trên Windows, máy chủ PostgreSQL và Windows Firewall cũng phải cho phép kết nối từ Docker.
4. Chạy bộ Compose dành cho trường:

   ```powershell
   docker compose -f docker-compose.school.yml up -d --build
   ```

5. Mở giao diện tại `http://localhost:5500` trên máy chủ. Không chạy lệnh nạp dữ liệu demo trên database thật.

`localhost` trong `DATABASE_URL` khi API chạy trong container sẽ trỏ về chính container API. URL-encode các ký tự đặc biệt trong username/password như `@`, `:`, `/`. Không để nguyên các giá trị mẫu như `USER`, `PASSWORD`, `HOST`, `DATABASE`; không commit hoặc chia sẻ `.env`.

Compose của trường hiện bind giao diện/API vào loopback (`127.0.0.1`), nên chỉ máy chủ truy cập trực tiếp được. Để giảng viên truy cập qua mạng trường, đặt reverse proxy HTTPS có kiểm soát truy cập trước ứng dụng rồi cấu hình proxy tới cổng `5500`;

Để quay lại chế độ demo, dùng `docker-compose.yml` mặc định. Chế độ demo có database và volume riêng, độc lập với database trường.

## Chạy backend trực tiếp trên Windows

Cách này phù hợp khi sửa code. Yêu cầu Python 3.11 trở lên và kết nối mạng để tải dependencies/model.

Tạo file cấu hình ở thư mục gốc nếu chưa có:

```powershell
Copy-Item .env.example .env
```

Trong `.env`, đặt `DATABASE_URL` tới PostgreSQL bạn muốn dùng. Khi backend chạy trực tiếp trên Windows, dùng `localhost` và cổng máy Windows: `5432` cho PostgreSQL cài trên máy, hoặc `5433` cho PostgreSQL demo Docker. Khác với chế độ Compose dành cho trường, backend chạy trực tiếp đọc `DATABASE_URL` từ `.env`.

Tạo môi trường Python và cài dependencies:

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Quay về thư mục gốc và chạy API cùng giao diện:

```powershell
cd ..
python run_local.py
```

Mở `http://localhost:5500`; nhấn `Ctrl+C` để dừng cả frontend và backend. API tự tạo extension và schema lúc khởi động. Nếu dùng PostgreSQL cài riêng, hãy cài pgvector tương thích và bảo đảm tài khoản trong `DATABASE_URL` có quyền tạo extension `vector` cùng các bảng.

### Nạp bộ dữ liệu thử nghiệm

Đây là cùng bộ dữ liệu demo `backend/data/test_questions.json` đã nêu ở trên, chỉ khác cách chạy script khi backend chạy trực tiếp trên Windows. Sau khi cấu hình `.env` ở thư mục gốc và cài dependencies, mở terminal tại `backend`, kích hoạt `.venv`, rồi chạy:

```powershell
python seed_questions.py
```

Script tự khởi tạo schema/extension nếu cần, tiền xử lý nội dung, tạo embedding và ghi câu hỏi cùng metadata vào database. Câu đã tồn tại cùng nội dung và môn học sẽ được bỏ qua khi chạy lại. Lần đầu chạy cần Internet để tải model.

## Xác thực & phân quyền (auth-service)

Hệ thống tách riêng dịch vụ xác thực (`auth-service`, Java 21 / Spring Boot, cổng `8090`) khỏi API câu hỏi (`backend`, Python / FastAPI, cổng `8000`):

- **Schema `auth`** do role `auth_user` sở hữu (lưu tài khoản, phân công học phần, refresh token hash SHA-256, audit log).
- **Schema `public`** do backend Python quản lý câu hỏi & vector embedding.
- **JWT `RS256`:** Java ký token và công bố public key tại `/.well-known/jwks.json`; Python chỉ verify qua `JWKS_URL`.

### Khởi tạo lần đầu khi clone repo

1. Sao chép `.env.example` thành `.env` và điền:
   ```env
   AUTH_DB_PASSWORD=mat_khau_rieng_cho_auth_user
   SEED_ADMIN_PASSWORD=mat_khau_admin_ban_dau
   ```
2. Mở file `auth-service/db/init_auth.sql`, thay `CHANGE_ME_AUTH_PASSWORD` (khớp với `AUTH_DB_PASSWORD`) và `CHANGE_ME_QBANK_PASSWORD` bằng mật khẩu riêng, rồi chạy file SQL này trên database `questionbank`.
3. Chạy `docker compose up -d --build` (demo) hoặc `docker compose -f docker-compose.school.yml up -d --build` (dùng PostgreSQL riêng).
4. Đăng nhập tại `http://localhost:5500/login.html` bằng tài khoản `admin` (mật khẩu là `SEED_ADMIN_PASSWORD`). Sau khi đăng nhập thành công lần đầu, nên xóa hoặc để trống `SEED_ADMIN_PASSWORD` trong `.env`.

> **Lưu ý:** Không commit file `.env`, các file khóa `*.pem`, `*.key` hoặc thư mục `auth-service/target/`.

## API chính

| Endpoint                                               | Mô tả                                      |
| ------------------------------------------------------ | ------------------------------------------ |
| `GET /api/health`                                      | Trạng thái API                             |
| `GET /api/subjects`                                    | Liệt kê môn học                            |
| `POST /api/subjects`                                   | Tạo môn học                                |
| `GET /api/questions`                                   | Danh sách câu hỏi gần đây                  |
| `POST /api/questions`                                  | Tạo câu hỏi                                |
| `POST /api/questions/import/preview`                   | Xem trước và kiểm tra file Excel           |
| `POST /api/questions/import/commit`                    | Lưu các dòng đã chọn từ bản xem trước      |
| `POST /api/questions/duplicates`                       | Kiểm tra câu gần trùng                     |
| `POST /api/search`                                     | Tìm kiếm ngữ nghĩa                         |
| `GET /api/metadata`                                    | Metadata hỗ trợ giao diện                  |
| `GET /api/exams/policy?total=N`                        | Ngưỡng trùng theo tổng số câu              |
| `POST /api/exams/matrix/propose`                       | Tự phân bổ ma trận Bloom × độ khó × chương |
| `POST /api/exams/sessions`                             | Tạo đợt thi                                |
| `POST /api/exams/batches`                              | Tạo ca thi và lưu ma trận                  |
| `POST /api/exams/batches/{id}/variants`                | Sinh mã đề nháp                            |
| `GET /api/exams/history`                               | Danh sách batch và mã đề cho cây lịch sử   |
| `GET /api/exams/variants/{id}?include_answer_key=true` | Xem mã đề cùng đáp án tham khảo            |
| `POST /api/exams/variants/{id}/release`                | Phát hành mã đề                            |
| `POST /api/exams/variants/{id}/discard`                | Hủy bản nháp                               |
| `POST /api/exams/subjects/{subject}/hard-unlock`       | Mở khóa câu khó, có ghi lịch sử            |

## Giới hạn prototype

- Nội dung đầu vào là văn bản, tối đa 20.000 ký tự ở tầng API.
- Câu hỏi dài được lưu nguyên văn và có vector riêng cho từng đoạn. Câu cũ cần được cập nhật vector bằng lệnh `python scripts/backfill_embedding_chunks.py` trong container API; cho đến lúc đó chúng tiếp tục được tìm bằng vector gộp cũ.
- Chưa hỗ trợ sửa/xóa câu hỏi, đang tích hợp dịch vụ đăng nhập/phân quyền auth-service (JWT RS256); các route API đang trong quá trình khóa dần theo role và học phần. API phát hành/mở khóa ghi tên người thao tác dạng văn bản, chưa xác thực danh tính.
- Ngưỡng similarity và chính sách trùng cần được đánh giá lại trên dữ liệu thực tế trước khi áp dụng cho quy trình chính thức.

## Tài liệu

- [README chi tiết đợt hoàn thiện đầu ra sinh đề](docs/README_EXAM_GENERATION.md)
- [Báo cáo rà soát chi tiết](docs/BAO_CAO_DANH_GIA_CHI_TIET.md)
- [Báo cáo thiết kế STS/STR](docs/BAO_CAO_STS_STR.md)
