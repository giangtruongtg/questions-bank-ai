# LMS Question Bank

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL%2016-4169E1?logo=postgresql&logoColor=white)
![pgvector](https://img.shields.io/badge/Vector%20Search-pgvector-4B6F44)
![Docker Compose](https://img.shields.io/badge/Deployment-Docker%20Compose-2496ED?logo=docker&logoColor=white)

Ứng dụng thử nghiệm hỗ trợ giảng viên quản lý và tái sử dụng ngân hàng câu hỏi. Hệ thống phát hiện câu hỏi gần trùng về ngữ nghĩa trước khi lưu, đồng thời hỗ trợ truy xuất câu hỏi theo nội dung và metadata học thuật.

Các kết quả similarity và thứ hạng được dùng để hỗ trợ rà soát. Giảng viên vẫn là người đánh giá mức độ trùng lặp và quyết định câu hỏi có phù hợp với mục tiêu học tập hay không.

## Chức năng

- Quản lý câu hỏi văn bản cùng môn học, chương, chuẩn đầu ra CLO, mức Bloom và độ khó.
- Cảnh báo câu gần trùng trong cùng môn học.
- Tìm kiếm ngữ nghĩa, lọc theo môn/chương/độ khó và ưu tiên kết quả theo CLO/Bloom.
- Lưu vector embedding trong PostgreSQL bằng extension pgvector.

## Kiến trúc xử lý

1. Backend chuẩn hóa nội dung và tách từ tiếng Việt bằng `underthesea`.
2. Model `bkai-foundation-models/vietnamese-bi-encoder` tạo embedding 768 chiều.
3. pgvector lưu trữ vector và hỗ trợ truy vấn cosine similarity.
4. STS biểu thị độ tương đồng ngữ nghĩa. STR kết hợp cosine similarity với mức khớp Bloom và CLO:

   `STR = 0.70 × cosine + 0.15 × Bloom + 0.15 × CLO`

Môn học, chương và độ khó được dùng làm điều kiện lọc. Ngưỡng cảnh báo mặc định là `0.82`; đây là giá trị khởi đầu từ thử nghiệm quy mô nhỏ, chưa được hiệu chỉnh trên bộ dữ liệu đại diện.

## Công nghệ

- **Backend:** Python, FastAPI, SQLAlchemy
- **Embedding:** Sentence Transformers và `bkai-foundation-models/vietnamese-bi-encoder`
- **Database:** PostgreSQL 16, pgvector
- **Frontend:** HTML, CSS, JavaScript
- **Triển khai:** Docker Compose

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
│   ├── seed_data.sql
│   ├── BAO_CAO_DANH_GIA_CHI_TIET.md
│   └── BAO_CAO_STS_STR.md
├── frontend/
├── .dockerignore
├── .env.example
├── docker-compose.yml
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

Tạo `.env` từ file mẫu và đặt mật khẩu database:

```powershell
Copy-Item .env.example .env
```

Khởi chạy các dịch vụ:

```bash
docker compose up -d --build
docker compose ps
```

Compose khởi chạy PostgreSQL/pgvector, API và frontend. Giao diện và tài liệu API có tại:

- **Frontend:** [http://localhost:5500](http://localhost:5500)
- **API docs:** [http://localhost:8000/docs](http://localhost:8000/docs)
- **Health check:** [http://localhost:8000/api/health](http://localhost:8000/api/health)

Model được tải khi có thao tác đầu tiên cần tạo embedding. Model cache và database được lưu trong Docker volumes.

### Dữ liệu minh họa

Nạp `docs/seed_data.sql` là tùy chọn. File này chứa dữ liệu mẫu đã được kiểm tra hiển thị trên giao diện. Chạy một lần trên database mới:

```powershell
docker compose cp docs/seed_data.sql db:/tmp/seed_data.sql
docker compose exec -T db psql -U postgres -d questionbank -v ON_ERROR_STOP=1 -f /tmp/seed_data.sql
docker compose exec -T db rm /tmp/seed_data.sql
```

Nếu thay `POSTGRES_USER` hoặc `POSTGRES_DB` trong `.env`, cập nhật các giá trị tương ứng trong lệnh `psql`. Không cần nạp dữ liệu mẫu để khởi động ứng dụng.

Có thể tạo lại embedding từ JSON bằng script:

```powershell
docker compose exec api python /app/seed_questions.py
```

Chỉ dùng một phương thức nạp dữ liệu trên cùng database nếu không muốn thêm các bản ghi trùng.

### Dừng dịch vụ

```bash
docker compose down
```

Lệnh trên giữ dữ liệu trong volumes. Để xóa cả database và model cache:

```bash
docker compose down -v
```

## Sử dụng PostgreSQL có sẵn

Mặc định, Compose tạo database riêng cho dự án. Nếu chạy backend trực tiếp trên máy, có thể trỏ `DATABASE_URL` trong `backend/.env` tới PostgreSQL hiện có; database cần cài extension pgvector.

Nếu API chạy trong container và database nằm trên máy Windows, host thường được khai báo là `host.docker.internal`. Khi đó cần cấu hình Compose để API không khởi động database đi kèm và không phụ thuộc vào service `db`.

## API chính

| Endpoint                         | Mô tả                     |
| -------------------------------- | ------------------------- |
| `GET /api/health`                | Trạng thái API            |
| `GET /api/questions`             | Danh sách câu hỏi gần đây |
| `POST /api/questions`            | Tạo câu hỏi               |
| `POST /api/questions/duplicates` | Kiểm tra câu gần trùng    |
| `POST /api/search`               | Tìm kiếm ngữ nghĩa        |
| `GET /api/metadata`              | Metadata hỗ trợ giao diện |

## Giới hạn prototype

- Nội dung đầu vào là văn bản, tối đa 20.000 ký tự ở tầng API.
- Model embedding có giới hạn token mỗi lần mã hóa; văn bản dài có thể không được xử lý đầy đủ.
- Chưa hỗ trợ nhập hàng loạt, sửa/xóa câu hỏi, đăng nhập, phân quyền hoặc sinh câu hỏi/đề thi.
- Ngưỡng similarity cần được đánh giá lại trên dữ liệu thực tế trước khi áp dụng cho quy trình chính thức.

## Tài liệu

- [Báo cáo rà soát chi tiết](docs/BAO_CAO_DANH_GIA_CHI_TIET.md)
- [Báo cáo thiết kế STS/STR](docs/BAO_CAO_STS_STR.md)