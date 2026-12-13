# NoteStudy

NoteStudy có landing page công khai và Note riêng theo tài khoản Supabase. Xem [hướng dẫn cài schema, ERD và Google OAuth](SUPABASE.md).

NoteStudy hỗ trợ đọc và hỏi đáp tài liệu PDF, Word (.docx) và PowerPoint (.pptx). Luồng Hybrid RAG định tuyến và viết lại câu hỏi bằng Gemini, tìm kiếm song song với vector Gemini và BM25, rồi hợp nhất thứ hạng bằng RRF (k=60) ngay trên máy. Máy chủ tạo trích dẫn dựa trên tên tệp và vị trí đã lập chỉ mục.

---

## 1. Kiến trúc & Công nghệ

- **Ngôn ngữ & Runtime**: Python 3.10+
- **Điều phối Agentic**: LangGraph (`StateGraph`) chạy song song 2 nhánh Vector và BM25, đồng bộ bằng list-edge join (`["vector_search", "keyword_search"] -> "fuse_candidates"`).
- **Mô hình ngôn ngữ**:
  - `gemini-3.8-flash`: Định tuyến, viết lại câu hỏi, trả lời trực tiếp và tạo câu trả lời có trích dẫn.
  - `gemini-embedding-001`: Vector 1536 chiều, tối ưu riêng cho văn bản tài liệu và truy vấn.
  - Câu hỏi tra cứu tìm bằng câu hỏi gốc, câu đã viết lại, từng ý con khi câu hỏi có nhiều chủ đề và bản dịch tiếng Anh của câu hỏi (để khớp tài liệu tiếng Anh), gộp kết quả bằng RRF, bỏ các đoạn chỉ có tiêu đề (như mục lục) rồi dùng tối đa `RERANK_TOP_N` đoạn (mặc định 8). Câu hỏi tổng hợp ý chính đọc các đoạn đã lập chỉ mục trong NoteStudy theo từng lô. Nếu một lượt chỉ xử lý được một phần, câu trả lời sẽ ghi rõ giới hạn.
- **Cơ sở dữ liệu & Tìm kiếm**: Supabase PostgreSQL + `pgvector` HNSW cosine + Persisted BM25 term tables (chấm điểm chính xác theo công thức Okapi BM25).
- **Giao diện web**: Tải tài liệu, đặt câu hỏi nối tiếp, chọn phạm vi theo tệp, xem trích dẫn ngay cạnh câu trả lời.

---

## 2. Thiết lập Môi trường & Khóa API

Tạo tệp `.env` dựa trên `.env.example`:

```powershell
Copy-Item .env.example .env
```

### Các biến môi trường chính:

| Biến môi trường | Bắt buộc | Mô tả |
| :--- | :--- | :--- |
| `GEMINI_API_KEY` | Có (khi chạy thật) | Khóa từ [Google AI Studio](https://aistudio.google.com/api-keys), dùng cho hỏi đáp và embedding |
| `SUPABASE_URL` | Có (khi chạy thật) | URL dự án Supabase (VD: `https://xyz.supabase.co`) |
| `SUPABASE_PUBLISHABLE_KEY` | Có (khi chạy thật) | Publishable key (hoặc khóa `anon` cũ). Máy chủ thao tác bằng phiên đăng nhập của từng sinh viên, không cần secret key |
| `GEMINI_CHAT_MODEL` | Không | Mặc định `gemini-3.8-flash` |
| `OLLAMA_BASE_URL` | Không | Địa chỉ phục vụ Ollama, mặc định `http://127.0.0.1:11434` |
| `OLLAMA_CHAT_MODEL` | Không | Model chat đã tải trong Ollama, mặc định `qwen3.5:9b` |
| `OLLAMA_ROUTER_MODEL` | Không | Model Ollama cho bước định tuyến và viết lại câu hỏi; để trống thì dùng `OLLAMA_CHAT_MODEL` |
| `OLLAMA_TIMEOUT_SECONDS` | Không | Thời gian chờ mỗi lần gọi Ollama, mặc định 240 giây để tính cả lúc nạp model |
| `GEMINI_EMBEDDING_MODEL` | Không | Mặc định `gemini-embedding-001`. Có thể dùng `gemini-embedding-2`. |
| `COHERE_API_KEY`, `COHERE_RERANK_MODEL` | Không | Có khóa thì Cohere (`rerank-v3.5`) xếp hạng lại ứng viên theo mức liên quan; nội dung các đoạn được gửi đến Cohere. Để trống thì giữ thứ tự RRF |
| `LOCAL_RERANK_MODEL` | Không | Reranker chạy trên máy, ví dụ `BAAI/bge-reranker-v2-m3`. Cần cài thêm `torch` (GPU RTX 50xx: `pip install torch --index-url https://download.pytorch.org/whl/cu128`) và `sentence-transformers`. Bị bỏ qua khi có `COHERE_API_KEY` |
| `CHUNK_SIZE` | Không | Độ dài đoạn trích theo ký tự (mặc định: `800`) |
| `CHUNK_OVERLAP` | Không | Độ gối đầu giữa các đoạn (mặc định: `120`) |
| `TOKENIZER_FOLD_ACCENTS`, `TOKENIZER_INCLUDE_BIGRAMS` | Không | Gập dấu và thêm cặp từ cho BM25, mặc định đều `false` |
| `VECTOR_TOP_K`, `KEYWORD_TOP_K` | Không | Số kết quả mỗi nhánh, mặc định `20` |
| `RRF_K` | Không | Hằng số hợp nhất thứ hạng RRF (mặc định: `60`) |
| `RRF_MAX_RESULTS` | Không | Số đoạn sau hợp nhất, mặc định và giới hạn trên `20` |
| `RERANK_TOP_N` | Không | Số đoạn tối đa dùng để trả lời (mặc định `8`, tối đa `20`) |
| `RERANK_SCORE_THRESHOLD` | Không | Ngưỡng điểm RRF. Mặc định để trống vì điểm RRF dùng thang khác điểm từ dịch vụ reranker. |
| `BM25_K1`, `BM25_B` | Không | Tham số BM25 |
| `EMBEDDING_BATCH_SIZE`, `HTTP_TIMEOUT_SECONDS`, `MAX_RETRIES` | Không | Số đoạn mỗi lô embedding, thời gian chờ và số lần thử lại |
| `MAX_UPLOAD_BYTES`, `MAX_HISTORY_TURNS`, `LOG_LEVEL` | Không | Giới hạn kích thước tệp, số tin nhắn lịch sử được xử lý và cấp log |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Không | OAuth Web Client cho **Hộp thư học tập (Gmail)**; để trống thì ẩn tính năng kết nối Gmail |
| `MAIL_TOKEN_ENCRYPTION_KEY` | Khuyến nghị | Khóa bí mật mã hóa `refresh_token` Gmail tại tầng ứng dụng trước khi lưu vào Supabase |
| `TRUST_PROXY_HEADERS`, `ENABLE_DOCS` | Không | Bật `TRUST_PROXY_HEADERS=true` khi chạy sau reverse proxy HTTPS; đặt `ENABLE_DOCS=false` để ẩn `/docs` |

Chỉ mục SQL dùng vector 1536 chiều. Một PDF tải lại trong cùng mô hình embedding giữ bản ghi đầu tiên. Sau khi đổi mô hình embedding, tải lại PDF để tạo chỉ mục cho mô hình mới. Cả tìm kiếm vector, BM25 và danh sách tài liệu chỉ dùng chỉ mục của mô hình đang cấu hình.

Có thể truyền triển khai khác của `RankFusionStrategy`, `KeywordRetriever` hoặc `Reranker` khi khởi tạo `GraphService`. Xem [các interface](retrieval/interfaces.py) và [cấu hình đầy đủ](config/settings.py).

---

## 3. Khởi tạo Cơ sở dữ liệu Supabase

Chạy lần lượt các script SQL trong thư mục `sql/` từ `004` đến `012` trong SQL Editor của Supabase theo [SUPABASE.md](SUPABASE.md):
- `004_account_notestudy.sql` → `006_batched_index.sql` → `005_study_history.sql` → `008_delete_account_cascade.sql` (tài khoản, Note, chỉ mục theo lô, ôn tập).
- `007_study_mail.sql` → `009_mail_send.sql` → `010_mail_attachments.sql` → `011_hardening_and_mail_fixes.sql` (Hộp thư học tập, soạn/duyệt/gửi thư, đính kèm tệp và ràng buộc khóa ngoại ghép).
- `012_chunk_page_end.sql` (trả về khoảng trang của đoạn khi truy xuất).

---

## 4. Cài đặt Thư viện & Chạy Kiểm thử Offline

Khi tải PDF, NoteStudy tự chọn cách chia theo từng vùng. Bảng và mục có tiêu đề giữ cấu trúc. Đoạn dài được chia ở ranh giới đoạn, câu hoặc từ. Văn xuôi dài ít tiêu đề có thể dùng embedding để tìm điểm chuyển chủ đề, với ngân sách tối đa 80 câu mỗi tài liệu. Mã, log và chuỗi dài dùng cửa sổ ký tự chồng lấn. Nếu bước nhận diện ngữ nghĩa không dùng được, hệ thống chuyển sang chia đệ quy.

Mỗi đoạn lưu kỹ thuật chia, tên mục nếu nhận diện được và số trang gốc.

Hệ thống được thiết kế hoàn toàn có thể chạy kiểm thử ngoại tuyến (offline tests) mà không cần kết nối mạng hay khóa API thật nhờ hệ thống test doubles:

```bash
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pytest -q
```

Bộ kiểm thử bao gồm:
- `tests/test_chunker.py`: Kiểm thử cắt đoạn trong trang, định danh SHA-256 xác định và tính toàn vẹn của mã chunk.
- `tests/test_tokenizer_bm25.py`: Kiểm thử bộ tách từ tiếng Việt NFC, gập dấu và chấm điểm exact BM25.
- `tests/test_fusion.py`: Kiểm thử hợp nhất xếp hạng Reciprocal Rank Fusion (RRF k=60).
- `tests/test_routing.py`: Kiểm thử hai nhánh rẽ (PDF retrieval vs Direct conversation) và truyền bộ lọc `SearchFilters`.
- `tests/test_e2e.py`: Lập chỉ mục PDF tiếng Việt có trang trống, chống trùng, hỏi nối tiếp bằng Gemini và Ollama với bộ lọc và đối chiếu trang trong trích dẫn.
- `tests/test_account_routes.py`: Xác thực phiên Supabase, cô lập dữ liệu giữa tài khoản, tải tệp, lập chỉ mục nền, hỏi đáp, xóa tệp và Note.
- `tests/test_notes.py`: Giới hạn câu hỏi theo tệp được nhắc tên hoặc được chọn, cả khi tra cứu và khi tổng hợp.
- `tests/test_study.py`: Tạo quiz, flashcard, mindmap từ tài liệu chọn và lưu lịch sử ôn tập.
- `tests/test_mail.py` & `tests/test_mail_send.py`: Đọc/phân tích Gmail, mã hóa `refresh_token`, phân trang đồng bộ, hỏi đáp hộp thư nhiều lượt, soạn–duyệt–đính kèm–gửi thư với SHA-256 digest, phục hồi trạng thái `sending`, và security headers / `/health`.

### Đánh giá chất lượng hỏi đáp (cần mô hình thật)

`evals/questions.yaml` chứa bộ câu hỏi có ý bắt buộc, trang nguồn và kỳ vọng (tra tài liệu hay trả lời trực tiếp, tóm tắt, ngôn ngữ, từ chối khi thiếu bằng chứng). `evals/run_eval.py` chạy graph thật trên bản xuất các đoạn của một note (JSON gồm hàng `ns_files` và `ns_chunks` có embedding) rồi chấm từng câu:

```bash
.venv\Scripts\python.exe -m evals.run_eval --dump note_a.json --dump note_b.json --provider ollama --provider gemini --runs 2 --out results.jsonl --label thu-nghiem
```

Mỗi lần chạy đủ bộ gọi Gemini vài trăm lần; với khóa miễn phí, hai đến ba lần chạy có thể hết hạn mức trong ngày và ảnh hưởng ứng dụng đang dùng cùng khóa.

---

## 5. Khởi chạy Ứng dụng NoteStudy

Chạy máy chủ backend (localhost):

```powershell
.venv\Scripts\python.exe -m api.main
```

Giao diện dùng React, TypeScript và Vite trong [frontend](frontend). Dùng Node.js 22.12 trở lên.

Để phát triển giao diện, giữ FastAPI chạy ở cổng 8000 rồi mở một terminal khác tại thư mục gốc:

```powershell
npm --prefix frontend ci
npm --prefix frontend run dev
```

Mở `http://127.0.0.1:5173/`. Vite chuyển các yêu cầu hỏi đáp, thư viện và tải tài liệu đến FastAPI.

Để FastAPI phục vụ giao diện, chạy `npm --prefix frontend ci` rồi `npm --prefix frontend run build`. Vite tạo `frontend/dist`. Khởi động FastAPI sau khi có bản build. Khi đóng gói Python để phân phối kèm giao diện, tạo bản build trước khi dựng wheel.

Truy cập `http://127.0.0.1:8000/` để tạo, mở, đổi tên hoặc xóa NoteStudy. Trong mỗi NoteStudy, có thể chọn nhiều tệp PDF, DOCX và PPTX một lần. Các tệp tự vào hàng đợi lập chỉ mục và hiển thị trạng thái riêng. Hỏi đáp dùng các tài liệu được tick trong thư viện; mặc định là tất cả. Trích dẫn hiển thị tên tệp, đoạn nguồn và trang PDF, mục Word hoặc số slide PowerPoint. Word chia mục theo Heading hoặc theo từng đoạn và bảng khi tệp không có Heading.

Tệp gốc, trạng thái xử lý, chỉ mục và lịch sử nằm trên Supabase theo tài khoản. Xóa lịch sử giữ lại tệp và chỉ mục. Xóa một tệp xóa cả chỉ mục của tệp đó. Xóa NoteStudy xóa toàn bộ.

`POST /notes/{note_id}/uploads` nhận một tệp PDF, DOCX hoặc PPTX qua multipart `file`, phản hồi 202 và lập chỉ mục tự động. Gọi `GET /notes/{note_id}/uploads` để xem trạng thái từng tệp. `POST /notes/{note_id}/ask` nhận `question`, `chat_provider`, và `doc_ids` hoặc `doc_id` tùy chọn để giới hạn tệp. `POST /notes/{note_id}/study` nhận `kind` (`quiz`, `flashcards` hoặc `mindmap`), `count`, `chat_provider` và `doc_ids` tùy chọn, rồi tạo bài ôn tập từ các tệp đã chọn: quiz và flashcard gọi mô hình riêng cho từng tệp và chia đều số lượng, mindmap gồm các nhánh chủ đề; mỗi mục ghi tệp và trang nguồn, mỗi lần tạo được lưu vào `ns_study` (cần chạy `sql/005_study_history.sql`, giữ 30 lần mới nhất mỗi Note); `GET /notes/{note_id}/study` liệt kê và `DELETE /notes/{note_id}/study/{id}` xóa một lần tạo. `GET /notes/{note_id}` trả về lịch sử với mốc thời gian và nguồn. Mọi endpoint `/notes` cần header `Authorization: Bearer <access token>` của Supabase.

```json
{
  "question": "Hạn nộp hồ sơ học bổng là khi nào?",
  "chat_provider": "ollama"
}
```

`chat_provider` nhận `gemini` hoặc `ollama`. Bỏ qua trường này sẽ dùng Gemini. Phản hồi trả lại nhà cung cấp thực tế trong cùng trường. Có thể thử cả hai ở `/docs` hoặc chọn **Mô hình trả lời** ngay trên ô nhập câu hỏi. Giao diện dùng Gemini khi mở trang và xử lý câu hỏi nối tiếp theo lịch sử của từng nhà cung cấp.

Để thử Ollama, khởi chạy máy chủ cục bộ và tải model trùng với `OLLAMA_CHAT_MODEL` (ví dụ `ollama pull qwen3.5:9b`). Nếu dùng bản Windows giải nén ở ổ H, chạy trong PowerShell để dùng thư mục model ở ổ H.

```powershell
$env:OLLAMA_MODELS = 'H:\Ollama\models'
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_NO_CLOUD = '1'
& 'H:\Ollama\ollama.exe' serve
```

Ollama thực hiện phân loại, viết lại câu hỏi và sinh câu trả lời. Nhánh tra tài liệu vẫn dùng Gemini để tạo embedding truy vấn và dùng chung chỉ mục Supabase hiện có. Lỗi Ollama được trả về để người dùng có thể chọn lại nhà cung cấp.

---

## 6. Lưu ý & Giới hạn Thực tế

1. **Chạy trên máy cục bộ**: Máy chủ mặc định lắng nghe ở `127.0.0.1`. Dữ liệu được bảo vệ bằng đăng nhập Supabase và RLS; khi đưa ra Internet, cần thêm HTTPS và giới hạn tần suất gọi.
2. **Tài liệu PDF Scan / Dạng ảnh**: Hiện tại `pypdf` chỉ trích xuất văn bản số hóa dạng text. Tệp PDF scan hoặc ảnh thuần túy không chứa text stream sẽ được hệ thống thông báo trạng thái trang trống tiếng Việt (`partial_blank` hoặc báo lỗi nếu 100% trang không có chữ). Cần bổ sung OCR nếu muốn xử lý tài liệu scan.
3. **Cơ chế chống gian lận trích dẫn (Hallucination)**: Mô hình ngôn ngữ chỉ được phép trả về danh sách luận điểm (`claims`) liên kết với mã `chunk_id` có trong danh sách cung cấp. Toàn bộ nhãn số trang và tên tệp đều do máy chủ tự sinh dựa vào siêu dữ liệu đã kiểm chứng, hoàn toàn không tin cậy số trang do LLM tự bịa ra.
