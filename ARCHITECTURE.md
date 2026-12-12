# NoteStudy — Kiến trúc và kỹ thuật theo luồng

Đối chiếu mã nguồn: **12/12/2026**, nhánh `fix/ask-history-save-failure` (gồm các thay đổi chưa commit).
Chi tiết hành vi từng bước, lỗi và giới hạn: xem [SYSTEM_FLOWS.md](SYSTEM_FLOWS.md). Tài liệu này là bản đồ tổng quan: mỗi luồng một sơ đồ và các kỹ thuật được dùng ở luồng đó.

## 0. Kiến trúc tổng thể

```mermaid
flowchart LR
    UI["React + Vite<br/>NoteWorkspace · StudyPanel · Mindmap · MailWorkspace"]
    API["FastAPI<br/>api/account_routes.py · mail_routes.py"]
    ING["ingest/<br/>trích xuất · chia đoạn · token"]
    G["graph/ (LangGraph)<br/>hỏi đáp · tóm tắt · ôn tập · thư"]
    R["retrieval/<br/>embedding · BM25 · RRF · rerank · chat client"]
    SB[("Supabase<br/>Postgres + pgvector + RLS<br/>Storage · Auth")]
    GEM["Gemini<br/>embedding + chat"]
    OLL["Ollama qwen3:4b<br/>(chat cục bộ)"]
    CO["Cohere rerank-v3.5"]
    GM["Gmail API"]

    UI -- "JWT Supabase" --> API
    API --> ING --> R
    API --> G --> R
    R --> SB
    R --> GEM
    R --> OLL
    R --> CO
    API --> GM
```

| Tầng | Thành phần | Vai trò |
| --- | --- | --- |
| Giao diện | React/TypeScript, Vite, KaTeX (`MathMarkdown`, `looseMath`) | Note, hỏi đáp, ôn tập, mindmap, thư; hiển thị công thức |
| API | FastAPI, BackgroundTasks | Xác thực JWT Supabase, kiểm quyền Note, lập chỉ mục nền |
| Điều phối | LangGraph `StateGraph` ([graph/builder.py](graph/builder.py)) | Luồng hỏi đáp có rẽ nhánh và chạy song song |
| Dữ liệu | Supabase Postgres + pgvector, RLS, Storage, RPC `ns_*` ([sql/](sql/) 004–011) | Tài khoản, Note, tệp, chunk, vector, lịch sử, ôn tập, thư |
| Embedding | Gemini `gemini-embedding-001`, 1536 chiều, `taskType` QUERY/DOCUMENT | Vector cho chunk và truy vấn |
| Chat | Gemini (`temperature=0`) hoặc Ollama `qwen3:4b` (`num_ctx` 8192, `think=False`, JSON schema) | Định tuyến, viết lại, trả lời, tóm tắt, ôn tập, thư |
| Rerank | Cohere `rerank-v3.5` → cross-encoder cục bộ → giữ thứ tự RRF | Xếp lại ứng viên |
| Độ bền | `retry.with_retries` (lỗi tạm thời, `Retry-After`), `structured_json` (sửa escape LaTeX trong JSON) | Gọi dịch vụ ngoài an toàn |

---

## 1. Luồng tải tài liệu và lập chỉ mục

```mermaid
flowchart TD
    A[Người dùng chọn tệp PDF/DOCX/PPTX] --> B["POST /notes/{id}/uploads<br/>kiểm đuôi, ≤25 MiB<br/>doc_id xác định từ byte tệp → chống trùng"]
    B --> C["Lưu Storage + hàng ns_files 'queued'<br/>trả 202"]
    C --> D[[BackgroundTasks<br/>attempt UUID]]
    D --> E["Trích xuất văn bản<br/>pypdf + pdf_math → LaTeX<br/>python-docx / python-pptx"]
    E --> F["Adaptive chunker<br/>fixed · recursive · structural · semantic · table"]
    F --> G["Tokenizer tiếng Việt (regex)<br/>→ term_freqs cho BM25"]
    G --> H["Gemini embedding<br/>lô 32, 4 lô song song"]
    H --> I["ns_stage_chunks (25 đoạn/lần)<br/>+ heartbeat"]
    I --> J["ns_finish_index<br/>công bố tệp 'ready'"]
    E -. lỗi .-> X[Tệp 'failed' + lý do]
    H -. lỗi .-> X
```

| Kỹ thuật | Chi tiết |
| --- | --- |
| Công thức PDF → LaTeX | [ingest/pdf_math.py](ingest/pdf_math.py): dựng lại `^{}`/`_{}` từ vị trí, cỡ chữ, font toán (CMMI/CMSY/Cambria Math) |
| Chia đoạn thích ứng | [ingest/adaptive_chunker.py](ingest/adaptive_chunker.py): chọn chiến lược theo cấu trúc tài liệu; `chunk_size` 800, `overlap` 120 |
| Chia theo ngữ nghĩa | `_topic_groups`: embedding câu (ngân sách 80 câu), cắt nơi độ tương đồng cosine giảm |
| Nhận diện tiêu đề / mục lục | `_is_heading_line` (câu đánh số không phải tiêu đề), `is_contents_page_chunk` (≥80% dòng kết thúc bằng số trang) |
| Token hóa | [ingest/tokenizer.py](ingest/tokenizer.py): regex, tùy chọn bỏ dấu hoặc bigram; không dùng thư viện NLP ngoài |
| Ghi chỉ mục theo lô | `ns_stage_chunks` → `ns_finish_index`; `attempt` + heartbeat chống hai lần chạy ghi đè nhau |

---

## 2. Luồng hỏi đáp (Hybrid RAG có trích dẫn)

```mermaid
flowchart TD
    Q[Câu hỏi + tệp đang tick + lịch sử 'ns_exchanges'] --> RQ[route_query]
    RQ -->|"regex yêu cầu tóm tắt"| OV[[Luồng tóm tắt §3]]
    RQ -->|"router model: direct"| SM{"Note có tài liệu<br/>và không phải xã giao?"}
    SM -->|có| RW
    SM -->|"không (chào, cảm ơn…)"| DA[generate_direct_answer]
    RQ -->|"router: pdf / search"| RW[rewrite_query<br/>câu độc lập từ lịch sử]
    RW --> MF["apply_metadata_filter<br/>tên tệp trong câu hỏi → thu hẹp phạm vi"]
    MF -->|overview| OV
    MF --> VS["vector_search<br/>Gemini embed → ns_search_vector (20/truy vấn)"]
    MF --> KS["keyword_search<br/>BM25 chính xác k1=1.5 b=0.75 (20/truy vấn)"]
    VS --> FU["fuse_candidates<br/>RRF k=60 → ≤20 ứng viên"]
    KS --> FU
    FU --> RR["rerank_candidates<br/>Cohere / cục bộ / giữ nguyên"]
    RR --> SC["select_context<br/>bỏ đoạn chỉ tiêu đề, trang mục lục → top 8"]
    SC --> GA["generate_grounded_answer<br/>claims + mã C1..Cn"]
    GA --> TR{"Nguồn tiếng Anh,<br/>trả lời tiếng Việt?"}
    TR -->|có| TL[Dịch từng ý còn tiếng Anh]
    TR -->|không| VC
    TL --> VC["verify_claims_and_build_citations<br/>bỏ ý không nguồn, số liệu/địa danh lạ"]
    VC --> SV[Lưu ns_exchanges → trả NoteExchange]
    DA --> SV
```

| Bước | Kỹ thuật |
| --- | --- |
| Định tuyến | Router model trả JSON (`route`, `mode`, `answer_language`, ≤3 câu hỏi con, bản tiếng Anh); quy tắc mã sửa lựa chọn sai: regex tóm tắt, `_is_small_talk`, ép về tài liệu khi Note có tệp, sửa ngôn ngữ |
| Prompt theo provider | `load_prompt(name, profile)` dùng `prompts/<name>.ollama.md` nếu có (hiện chưa có tệp nào) |
| Viết lại câu hỏi | Gọi model khi có lịch sử; lịch sử đã bỏ phần "Nguồn" và tên tệp để không thu hẹp phạm vi sai |
| Phạm vi tệp | `resolve_document(strict=True)` cho câu gốc, `strict=False` cho câu viết lại |
| Truy xuất đa truy vấn | Câu viết lại + câu gốc + câu hỏi con + bản tiếng Anh; vector và BM25 chạy song song trong LangGraph |
| Hợp nhất | Reciprocal Rank Fusion; bỏ ảnh hưởng truy vấn tiếng Anh khi kết quả đầu chủ yếu tiếng Việt |
| Sinh có căn cứ | Đoạn trích escape trong XML, mô hình chỉ trả `claims` kèm mã đoạn; tên tiếng Anh đổi sang tên Việt chính thức ([glossary.yaml](prompts/glossary.yaml)) |
| Kiểm chứng | Chỉ chấp nhận mã đoạn đã cấp; loại ý có "trang N"/số liệu/địa danh không có trong đoạn được dẫn; nguồn do máy chủ dựng từ metadata |
| Dự phòng | Embedding truy vấn lỗi → vẫn chạy BM25; không có ý hợp lệ → `insufficient_context` |
| Lưu lịch sử | Lịch sử dùng chung cho mọi provider; lưu thất bại → trả đáp án với `id=0` |

---

## 3. Luồng tóm tắt tài liệu (map-reduce)

```mermaid
flowchart TD
    S["Yêu cầu tóm tắt<br/>(regex hoặc router chọn overview)"] --> RO["read_overview<br/>đọc ≤400 chunk/tệp, theo thứ tự trang"]
    RO --> SP["Chia lô theo tệp, chọn đoạn rải đều<br/>OverviewBudget theo provider"]
    SP --> M1[Lô 1 → ý chính]
    SP --> M2[Lô 2 → ý chính]
    SP --> Mn[Lô n → ý chính]
    M1 --> RD["overview_reduce<br/>gom ý theo từng tệp, ≤16 ý/tệp"]
    M2 --> RD
    Mn --> RD
    RD --> VC[Kiểm chứng trích dẫn như §2]
    VC --> CN["coverage_note<br/>số đoạn đã đọc, số lô lỗi"]
```

| Provider | Tối đa lô | Đoạn/lô | Ký tự/lô | Song song |
| --- | --- | --- | --- | --- |
| Ollama (mô hình nhỏ) | 10 | 12 | 7.600 | 1 |
| Gemini | 12 | 28 | 26.000 | 4 |

Kỹ thuật: lấy mẫu rải đều (không theo câu hỏi), một lô không trộn tệp, lô lỗi được bỏ qua và ghi vào `coverage_note`, reduce lỗi thì chọn ý rải đều.

---

## 4. Luồng ôn tập: quiz, flashcard, mindmap (khái niệm trước)

```mermaid
flowchart TD
    U["POST /notes/{id}/study<br/>loại, số lượng, provider, tệp đang tick"] --> AV["Đọc 2 bài cũ cùng loại<br/>→ danh sách avoid (≤30)"]
    AV --> RD["Đọc ≤400 chunk/tệp theo thứ tự"]
    RD --> SEC["Chia mỗi tệp thành ≤4 phần liên tiếp"]
    SEC --> CC["study_concepts mỗi phần<br/>+ already_covered = avoid"]
    CC --> PK["_pick_concepts<br/>gộp trùng, ưu tiên xuất hiện nhiều, giữ thứ tự trang"]
    PK --> K{Loại?}
    K -->|Quiz| QZ["Mỗi khái niệm: study_quiz<br/>chunk gốc + 2 chunk liên quan + khái niệm khác làm nhiễu"]
    K -->|Flashcard| FC["study_flashcards + khối concepts<br/>(mỗi tệp một lần gọi)"]
    K -->|Mindmap| MM["study_mindmap + khối concepts<br/>(một lần gọi, không dùng avoid)"]
    PK -. không rút được .-> FB[Dùng chunk rải đều]
    FB --> FC
    FB --> MM
    QZ --> CL["Làm sạch: bỏ nguồn lạ, 4 đáp án khác nhau,<br/>xáo đáp án"]
    FC --> CL
    MM --> CL
    CL --> SV["Lưu ns_study (giữ 30 bài)<br/>lỗi lưu → id=0"]
```

Kỹ thuật: tách hiểu nội dung (rút khái niệm) khỏi sinh câu hỏi; chọn đoạn bổ trợ bằng độ trùng từ (`_support`); `avoid` để "Tạo lại" ra câu khác; đáp án đúng được xáo phía máy chủ.

---

## 5. Luồng thư Gmail

```mermaid
flowchart LR
    C[OAuth Gmail] --> T["Refresh token<br/>Encrypt-then-MAC"]
    T --> SY["Đồng bộ thư"] --> EX["mail_extract<br/>việc cần làm, hạn nộp"]
    EX --> DL[Bảng hạn nộp]
    SY --> AS["mail_ask<br/>chọn ≤60 thư theo trùng từ khóa"]
    SY --> CP["mail_compose<br/>soạn nháp"] --> AP["Duyệt: digest SHA-256<br/>của bản đã xem"] --> SD["Gửi qua Gmail<br/>≤20 thư/24 giờ"]
```

---

## 6. Luồng kiểm thử và đánh giá

```mermaid
flowchart LR
    PT["pytest (231 test)<br/>tests/record_run.py"] --> TH[reports/test-history/]
    QY["evals/questions.yaml<br/>37 câu: S, W, abstain"] --> RE["evals/run_eval.py<br/>gọi graph thật"]
    RE --> SC["Chấm regex: must / must_not / ideas<br/>+ Recall, MRR của ngữ cảnh"]
    SC --> EH[reports/eval-history/*.jsonl]
    SC --> CL{"Lỗi truy xuất<br/>hay lỗi sinh?"}
```

Kết quả gần nhất (Ollama `qwen3:4b`): 33/37, từ chối đúng 4/4, Recall ngữ cảnh khoảng 94%, MRR 0,79. Các câu còn sai: S12 (truy xuất), W03, W08, W13 (sinh câu trả lời).
