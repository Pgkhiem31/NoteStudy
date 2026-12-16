# Tiến độ xử lý prompt của NoteStudy

Dùng file này để lưu mốc bàn giao cho từng yêu cầu cần tiếp tục qua nhiều lượt hoặc nhiều phiên. Sau khi reset usage, tìm mục theo mã hoặc tiêu đề, đối chiếu với workspace rồi tiếp tục từ **Bước tiếp theo**.

## Prompt đang theo dõi

### P-20261216-01 — Bỏ chức năng thinking

- **Hoàn tất (16/12)** — Gỡ nút "Suy nghĩ kỹ" + cảnh báo (`NoteWorkspace.tsx`, `api.ts`, `styles.css`), trường `thinking` (`api/models.py`, `account_routes.py`, `graph/state.py`, `graph/service.py`, `graph/builder.py`), tham số `think` ở `interfaces.py`, `gemini_clients.py` (bỏ `thinking_config`), `ollama_client.py` (mô hình biết nghĩ luôn gửi `think:false`, `num_predict` cố định 3072). Test cập nhật. pytest 356 passed, 6 skipped; `tsc`, `vite build` đạt. Mục P-20261213-10 ở dưới chỉ còn là lịch sử. Chưa commit.

### P-20261213-10 — Chế độ thinking bật/tắt cho mọi mô hình

- **Yêu cầu** — Người dùng muốn bật/tắt thinking cho cả Gemini lẫn mô hình cục bộ, tùy mô hình đang chọn. Trước đây chỉ có qwen3 bị tắt thinking (`think: false`), Gemini dùng mức mặc định của mô hình.
- **Đã làm (13/12)** — `complete_structured`/`complete_text` nhận `think: bool | None` (None = như cũ). Ollama hỏi `/api/show` một lần mỗi mô hình: có `thinking` thì gửi `think` (mặc định false), không có thì không gửi; Ollama cũ không liệt kê khả năng thì chỉ họ qwen3 được coi là biết nghĩ. Khi nghĩ, `num_predict` của lệnh có khuôn = 3072 + 6144. Gemini `thinking_config`: 2.5 dùng `thinkingBudget` (-1 / 0, Pro 128), 3+ dùng `thinkingLevel` (high / minimal, Pro low), mô hình cũ không gửi. Chỉ 2 lệnh viết câu trả lời (`answer_batch`, `generate_direct_answer`) nghe theo lựa chọn; định tuyến, viết lại câu hỏi, dịch, ôn tập, thư giữ như cũ. `NoteAskRequest.thinking` (None = mặc định), `GraphService.run(thinking=)`, `evals/run_eval.py --thinking on|off`. Giao diện: ô "Suy nghĩ kỹ (chậm hơn)" cạnh chọn mô hình trong Hỏi đáp, luôn gửi true/false.
- **Kiểm tra** — pytest 375 passed (test mới: Ollama nghĩ chỉ khi được yêu cầu và mô hình hỗ trợ, hỏi khả năng một lần; `num_predict` nới khi nghĩ; Gemini theo từng dòng mô hình; e2e: chỉ lệnh viết câu trả lời nhận `think=True`, gỡ dòng truyền → fail). `tsc`, `vite build` đạt. Gemini thật (`gemini-3.1-flash-lite`): `minimal` và `high` đều được chấp nhận, kể cả với JSON schema.
- **Eval (13/12 17:30)** — 37 câu Socket/WS, qwen3:4b, Cohere, 1 lượt, `OLLAMA_TIMEOUT_SECONDS=600` (`H:/NoteStudy_diag/v5work/eval_think_{on,off}.jsonl`). Bật: **36/37** (Socket 19/20 trượt S10 thiếu cổng UDP 9999/TCP 5000; WS 17/17), ý 93%, trung vị 42,4 s, tổng 41 phút, W17 tóm tắt 698 s. Tắt: **35/37** (S05, W13 — như mọi lượt trước), ý 90%, trung vị 5,1 s, tổng 6 phút, chậm nhất 60 s. Bật sửa được S05, W13 nhưng làm S10 trượt; chênh 1 câu trong 1 lượt nằm trong dao động. Kết luận: chậm ~8 lần, lợi ích nhỏ → để mặc định tắt, cho người dùng tự bật. Chưa commit (chờ người dùng).
- **Eval chạy lại (13/12 tối, người dùng yêu cầu)** — Đủ 73 câu (5 dump `v6_socket`, `v6_ws`, `new_c1`, `new_c2`, `new_hist`), qwen3:4b, Cohere, thinking tắt, 1 lượt; cần `PYTHONIOENCODING=utf-8` (không có thì vỡ khi in tên tệp tiếng Việt). Kết quả `H:/NoteStudy_diag/v5work/eval_20261213_rerun.jsonl`: **64/73**, ý 88%, trung vị 5,7 s; Context Recall 93%, Citation F1 70,8%. Trượt: S05, W13 (như cũ), W05, W06, W08, H14, C109, C110, C207. Backend không đổi từ lượt `think_off` (35/37). Chạy lại 6 câu mới trượt ×3 (`eval_20261213_recheck.jsonl`): W06, W08, H14, C110 đạt 3/3, C109 2/3 → dao động; **W05 trượt 3/3** (thiếu ý "digest SHA-256 của bản đã duyệt thay đổi", trang đúng đã vào ngữ cảnh → lỗi viết câu trả lời). Ollama đã tắt. Chưa sửa gì.
- **Eval qwen3:8b (13/12 tối, người dùng yêu cầu)** — Cùng 73 câu, cấu hình như trên, `OLLAMA_CHAT_MODEL=qwen3:8b` (`eval_20261213_8b.jsonl`): **67/73** (4b: 64/73), ý 90%, Context Recall 97% (4b 93%), Candidate Recall 100%, Citation F1 74,2% (4b 70,8%), từ chối đúng 7/7 (4b 5/7). Trung vị 8,6 s (4b 5,7 s), p90 38,7 s (4b 19 s), tổng 18,5 phút (4b 12,3). 8b sửa W05, W06, W08, W13, H14, C109, C110, C207; trượt mới S06, C104, C108, C201, C203 (đều có trang đúng trong ngữ cảnh). C201 có nói "nhân thêm thừa số r" và C203 có công thức tích phân dạng LaTeX nhưng bị chấm thiếu ý → một phần do cách chấm với công thức toán; C108 thật sự thiếu "D_u f = ∇f·u". Ollama đã tắt. Chưa đổi cấu hình.
- **Eval qwen3.5:9b (13/12 đêm, người dùng yêu cầu)** — Tải `qwen3.5:9b` vào `H:\Ollama\models` (9.0B, capabilities completion/vision/tools/thinking). Cùng 73 câu, cấu hình như trên (`eval_20261213_35_9b.jsonl`): **69/72 + 1 lỗi** (8b 67/73, 4b 64/73), ý 96%, Context Recall 97,2%, Citation F1 79,8% (8b 74,2%), từ chối 7/7; trung vị 8,0 s, p90 20,5 s (8b 38,7), tổng 18,5 phút, chậm nhất 116 s. Sửa so với 8b: S05, S06, C104, C203; trượt mới S10 (thiếu cổng UDP 9999/TCP 5000), H16 (tóm tắt thiếu ý); C108 vẫn trượt. **C201 lỗi 3/3 lần** sau ~77 s: `Ollama chat response has invalid or incomplete content` (`retrieval/ollama_client.py`: nội dung trống, `done=false` hoặc `done_reason=length`) — chưa xác định lý do cụ thể, nghi chạm giới hạn token. Ollama đã tắt. Chưa đổi cấu hình, chưa sửa mã.
- **Nguyên nhân C201 với qwen3.5:9b (13/12 đêm)** — Ghi lại phản hồi thô của Ollama bằng script tạm (scratchpad `probe_c201.py`, vá `_post` lúc chạy, không sửa repo). Lệnh viết câu trả lời có khuôn JSON (`format`, `think=false`, `temperature=0`, `num_predict=3072`) trả `done_reason=length`, `eval_count=3072`, 8 260 ký tự: claim đầu đúng (x = r cos θ, y = r sin θ, nhân thừa số r), sau đó mô hình viết lặp `\text{ }` đến hết giới hạn token → JSON dở dang → `ExternalServiceError`. Tài liệu (`new_c2.json`, 38 đoạn) không có `\text{` nào: mô hình tự sinh vòng lặp (giải mã tham lam temperature 0 + LaTeX). Mỗi lần mất 77–147 s. Hướng sửa (chưa làm, chờ người dùng): thêm phạt lặp cho lệnh có khuôn (`repeat_penalty`/`presence_penalty`), hoặc khi `done_reason=length` thì thử lại một lần với temperature > 0 / giới hạn token nhỏ hơn. Ollama đã tắt.
- **Công thức đỏ `\bigint`, `\bigintdouble` (13/12 đêm, ảnh người dùng gửi)** — Không đến từ tài liệu (`ingest/pdf_math.py` đổi ∫ thành `\int`; dump C1/C2 không có `\big…`): mô hình tự đặt tên lệnh, KaTeX không biết nên in đỏ. `frontend/src/MathMarkdown.tsx`: `macros` cho rehype-katex đổi `\bigint`→`\int`, `\bigintdouble`→`\iint`, `\biginttriple`→`\iiint`, `\bigoint`→`\oint`. Kiểm tra: KaTeX không còn màu lỗi với hai công thức trong ảnh (không có macros thì đỏ), `tsc`, `vite build`, node 7/7. Khác với lỗi vòng lặp C201 ở trên (chưa sửa). Đã commit và push lên main.
- **qwen3.5:9b làm mô hình chính, tóm tắt 25 lô (13/12 đêm, người dùng yêu cầu)** — `config/settings.py` mặc định `qwen3.5:9b`; `.env.example`, `README.md`, `ARCHITECTURE.md` theo; dòng `OLLAMA_CHAT_MODEL` trong `.env` đổi sang `qwen3.5:9b` (chỉ sửa đúng dòng đó). `SMALL_MODEL_OVERVIEW.batches` 10 → 25 (đọc ~300 đoạn thay vì ~120; `chunks`/`chars` giữ vì `num_ctx` 8192 trên GPU 8 GB; Gemini có ngân sách riêng). `tests/test_routing.py` cập nhật số theo ngân sách mới (330 trang → 300 đoạn; hai tệp 300 + 38 đoạn → 21 + 4 lô). pytest 375 passed. Còn tồn: vòng lặp `\text{ }` ở C201 với qwen3.5:9b chưa sửa. Đã commit và push lên main.
- **Thư mục `test_foreveryone/` (13/12 đêm, người dùng yêu cầu)** — `README.md` (các lớp kiểm thử, cách chạy pytest/frontend/`record_run.py`/eval/RLS, cách đọc kết quả, mốc 4b/8b/9b, phần chưa có test), `CHECKLIST.md` (thử tay: đăng nhập, tải tài liệu, hỏi đáp, quiz, flashcard, mindmap, Gmail, giao diện), `eval_questions_140.yaml` = 73 câu của `evals/questions.yaml` (giữ nguyên) + 47 câu mới (S21–S28, W18–W27, C112–C121, C210–C218, H17–H26), soạn từ nội dung 5 dump. Kiểm tra: 120 id không trùng, regex biên dịch được, mọi ý của câu mới khớp văn bản các trang ghi trong `pages` (sau khi gộp khoảng trắng; C121 là câu tiếng Anh trên tài liệu tiếng Việt). Bộ 120 câu chưa chạy với mô hình. Đã commit và push lên main.
- **Giao diện ô soạn (13/12, người dùng yêu cầu)** — Nút gửi thành nút tròn chỉ có mũi tên, bỏ dòng "Enter để gửi". Khi đang trả lời, cùng nút đó thành nút Dừng (ô vuông, `aria-label` đổi, giữ focus): `stop()` hủy yêu cầu, thêm thẻ "Đã dừng — Bạn đã dừng câu trả lời này."; `send` chỉ xóa `asking.current` nếu vẫn là yêu cầu của nó. Máy chủ: ngắt kết nối luồng thì `_answer_events` hủy tác vụ nên không lưu lịch sử. Nút "Suy nghĩ kỹ" chuyển thành nút tròn biểu tượng bộ não (`aria-pressed`, tooltip) cạnh nút gửi. Trạng thái AI (`WorkingStatus` trong `Loading.tsx`) thay vòng xoay bằng dải sáng chạy qua chữ (tắt khi giảm chuyển động); dùng cho Hỏi đáp và lúc tạo bài ôn tập. Kiểm tra: `tsc`, `vite build`, Node 7/7; xem trang tĩnh dựng từ CSS đã build trong Chrome (trạng thái rảnh/đang trả lời/đã dừng). Chưa thử trên app thật đã đăng nhập. Đã commit e4cfd27.
- **Chọn mô hình (13/12, người dùng yêu cầu)** — Người dùng muốn giữ kiểu sổ xuống. `ModelPicker.tsx`: nút viên thuốc hiện logo + tên mô hình đang chọn và mũi tên; bấm mở danh sách (`role=listbox`, `aria-activedescendant`) có logo, tên, mô tả ngắn, dấu ✓ ở mục đang chọn; Ollama đứng đầu. Bàn phím: mũi tên/Home/End, Enter/Space chọn, Escape đóng (không lan ra ngoài) và trả focus về nút, Tab hoặc bấm ra ngoài thì đóng. Ở ô soạn danh sách mở lên trên (`up`), ở Ôn tập mở xuống. Mặc định trong Note là Ollama. Lỗi 503 gợi ý đổi sang mô hình còn lại (cả Ollama → Gemini). Hộp thư giữ mặc định Gemini (đồng bộ nền sẽ lỗi khi Ollama không chạy). Kiểm tra: `tsc`, `vite build`; trang thử tạm trên Vite dev của người dùng (cổng 5173, đã xóa file thử): mở bằng chuột, chọn bằng phím, Escape, focus đúng. Đã commit và push lên main.
- **Logo tệp và hiệu ứng tải (13/12, người dùng yêu cầu)** — `FileIcon.tsx`: logo PDF/Word/PowerPoint theo đuôi tệp cạnh tên tệp trong thư viện (cả tệp đang tải và đang lập chỉ mục). Vòng xoay của tệp đang tải lên/lập chỉ mục thay bằng thanh chạy qua lại + chữ có dải sáng (`working-text`); đang chờ thì thanh mờ nhịp thở; lỗi thì chỉ chữ đỏ. Lúc tải danh sách tài liệu hiện 3 dòng khung xám có dải sáng thay vòng xoay. Tắt chuyển động khi người dùng chọn giảm chuyển động. Kiểm tra: `tsc`, `vite build`, ảnh chụp trang thử tạm trên Vite 5173 (đã xóa). Đã commit và push lên main.
- **Giao diện quiz mới (13/12, người dùng yêu cầu)** — `Quiz` trong `StudyPanel.tsx` hiện từng câu một trong thẻ: hàng số câu tròn (xanh đúng, đỏ sai, viền xanh dương câu đang xem; bấm để nhảy câu), đáp án có ô chữ A–D đổi thành ✓/✕, giải thích có viền màu, nút Câu trước / Bỏ qua·Câu tiếp / Xem kết quả; màn kết quả có vòng điểm. Mở lại quiz nhảy tới câu chưa làm đầu tiên (không đổi định dạng tiến độ đã lưu). Chuyển câu thì focus về tiêu đề câu. Thêm icon `check`, `cross`. Kiểm tra: `tsc`, `vite build`, node test, bấm thử trang tạm trên Vite 5173 (đã xóa). Đã commit và push lên main.
- **Giao diện flashcard mới (13/12, người dùng yêu cầu)** — `Cards` trong `StudyPanel.tsx`: dòng "Thẻ n/N · đã nhớ k" + Học lại, thanh xanh theo số thẻ đã nhớ, thẻ lớn bo 20px (mặt trước nhãn "Câu hỏi" + gợi ý lật, mặt sau nhãn "Đáp án" + nguồn), huy hiệu "Đã nhớ" ở góc thẻ, hàng nút tròn ‹ / Đánh dấu đã nhớ / ›; phím ← → chuyển thẻ khi focus trong khu thẻ. Giữ nguyên cách lật và lưu tiến độ. Màu đúng/sai (`--right`…) chuyển lên `.study-result` để quiz và thẻ dùng chung; bỏ `.study-progress` không còn dùng; thêm icon `back`. Kiểm tra: `tsc`, `vite build`, node test 7/7, bấm thử trang tạm trên Vite 5173 (đã xóa). Đã commit và push lên main.

### P-20261213-09 — Đồng bộ Gmail bỏ qua thư lỗi, quiz báo số câu và cho nhập số câu

- **Hoàn tất (13/12)** — (1) `api/mail_routes.py` `sync`: một thư Google trả lỗi hoặc không đọc được (`parse_message`) bị bỏ qua, các thư còn lại vẫn được lưu và thư đó được thử lại ở lượt sau. 403/409 (mất kết nối, Google chặn) vẫn báo lỗi để bộ theo dõi dừng. Nếu mọi thư mới đều lỗi thì trả 502, không báo thành công giả. Mỗi vòng `more=true` luôn lưu được ít nhất 1 thư nên không lặp vô hạn. (2) `graph/study.py`: quiz cũng ghi `requested_count`; `StudyPanel.tsx` báo "Đã tạo x/y câu|thẻ có nguồn hợp lệ" cho cả quiz và flashcard. (3) Ô chọn 3/5/10 được thay bằng ô nhập số nguyên (quiz 1–10, flashcard 1–20, bằng `MAX_COUNT`); số sai thì báo `role=alert` và khóa nút Tạo.
- **Kiểm tra** — Test mới `test_sync_skips_an_email_that_fails_but_not_a_lost_gmail_link`: hỏng khi gỡ bản sửa, qua khi có bản sửa. Test quiz kiểm thêm `requested_count`. pytest 373 passed, `tsc`, `vite build`, Node 7/7. Chưa xem giao diện thật trên trình duyệt (backend đã tắt).

### P-20261213-08 — Trích dẫn tương tác (P0) + đánh giá độ chính xác trích dẫn (P1)

- **Bước 0 (13/12)** — Baseline: 354 pytest, `npm run build` (tsc + Vite) đạt, Node 7/7. Đối chiếu f78b169: P0 phần lớn đã có từ P-20261213-07 (`SourceCitation.passages`, khử trùng `(doc_id, page_number, page_end)`, nút nhãn trong `AnswerContent.tsx`). Còn thiếu: test đủ các ca, lưu/đọc lại passages, trạng thái đang chọn (aria-pressed), không tự cuộn cuối khi đang xem nguồn. P1 chưa có: f78b169 chỉ có precision/recall theo số trang (không tách tài liệu, không F1/exact, MRR theo span); workspace hiện tính MRR theo trang đã mở rộng (lệch thứ hạng chunk).
- **Bước 1 (backend P0)** — Không cần sửa mã: test mới `test_passages_map_each_claim_to_its_own_verified_chunks` (1/nhiều chunk, chunk dùng chung, cùng trang, xuyên 2–3 trang, trùng tên khác doc_id, cùng trang đầu khác page_end, chunk_id ma, kiểm số liệu vẫn loại) và `test_passages_are_saved_and_old_answers_without_them_still_load` (lưu `ns_exchanges`, đọc lại qua `AskResponse`, câu cũ không passages). 69 pytest đạt.
- **Bước 2 (frontend P0)** — `AnswerContent.tsx`: trạng thái chọn bằng React (`aria-pressed` trên nút, `aria-current` + lớp `cited-passage` trên đoạn), mở `<details>` + focus + cuộn trong `useLayoutEffect`. `NoteWorkspace.tsx`: `followChat` chỉ tự cuộn cuối khi người dùng đang ở cuối (bật lại khi gửi câu hỏi/mở Note). CSS trạng thái hover/active/pressed. tsc sạch.
- **Bước 3 (P1)** — `evals/run_eval.py`: `cited_pages` (trang của `sources` cuối, mở rộng `page_end`, trang = (tệp, số trang), `page_end < page_number` → chỉ trang đầu + ghi `invalid_ranges`), `citation_metrics` (precision/recall/F1/all_expected/exact_match/missing/extra; None khi không có `pages`, câu từ chối hoặc direct), `score["citation"]` mới, `passed`/`checks` không đổi. Retrieval xếp hạng theo chunk: `graph/service.py` thêm `context_spans`/`candidate_spans` (giữ `context_pages`), `retrieval_metrics` dùng span, kết quả cũ vẫn chạy. Dòng JSONL thêm `doc`, `sources` (doc_id, filename, page_number, page_end). 14 test mới trong `tests/test_eval_scoring.py`.
- **Bước 4 (báo cáo)** — `citation_table` (macro theo câu, mẫu số + số câu loại + lỗi) in sau mỗi lượt chạy; `--report file.jsonl` tính lại offline, file cũ dùng `score.cited_pages`. Kết quả v2/v6/v7 ghi trong `reports/eval-history/README.md`. v7 tổng: citation P 78,6% R 83,3% F1 78,3%, exact 46,7% (30 câu có trang chuẩn).
- **Bước 5 (hồi quy)** — 370 pytest (trước 354), `npm run build` đạt, Node 7/7, `git diff --check` sạch (chỉ cảnh báo LF). Chrome headless (hồ sơ tạm, trang thử tạm qua Vite 5173 của người dùng, đã xóa): Enter/Space mở đúng nguồn, focus + cuộn tới đoạn đầu, highlight + `aria-current`, đổi trích dẫn bỏ highlight cũ, câu khác không bị ảnh hưởng, câu cũ không passages chỉ hiện nhãn (không nút), KaTeX hiển thị, 1366 px và 375 px không tràn ngang, không lỗi console. Chưa thử với tài khoản thật/Note thật.
- **Bước tiếp theo** — Không còn trong phạm vi. Khi có dump Lịch sử 12 / Chương 1 / Chương 2, chạy eval để có số citation các tài liệu đó.

### P-20261213-06 — Kiểm tra hai nhánh đẩy lên GitHub rạng sáng 13/12

- **Đã xác nhận** — GitHub ghi nhận `feat/two-stage-chunking-pipeline` lúc 01:45, cập nhật cuối 02:03 (`0dc915f`) và `codex/ns4-cross-paged-chunking` lúc 02:13 (`f78b169`), giờ Việt Nam. Cùng gốc `468b866`. Đã fetch, giữ nguyên nhánh làm việc có thay đổi cục bộ.
- **Mốc kiểm thử** — PR #2 còn pipeline lập chỉ mục, đã hoàn tác chia đoạn 2 bước. Pytest trên bản sao sạch đạt 231/232, lỗi `peak_stages == 2`. PR #3 đạt 255/255 pytest, 5/5 Node, TypeScript và Vite build đạt. `git merge-tree` báo xung đột ở `retrieval/supabase_store.py`. Sandbox lỗi khởi động, đã chạy kiểm tra riêng trong thư mục tạm.
- **Đã kiểm tra xong** — Test PR #2 trượt 20/20 lần trên Windows. Bản gộp tạm giữ cả `_serialize_chunk` và `_page_end` đạt 256/257, cùng lỗi. Riêng `tests/test_batched_index.py` đạt 6/6 khi thay sleep ở mock ghi lô bằng Event có timeout trong bản sao tạm. Chưa đo tốc độ thật, embedding chạy tuần tự từng lô và SQL 006 khóa dòng Note khi ghi.
- **Phát hiện** — Cả hai thiếu bản sửa cục bộ R1 (chọn 1 tệp, RPC vector nhận `filter_doc_id=None`). Đã tái hiện R2 trên #3 và bản gộp khi `english_query` trùng câu gốc và kết quả tiếng Việt, RRF mất nguồn và weighted báo lỗi. Tóm tắt với cửa sổ 2048 token giữ 608/800 ký tự trong mẫu thử, vẫn tính đủ 1 đoạn. Chưa chạy dịch vụ thật. Không chỉnh mã ứng dụng, không merge hoặc push.
- **Nếu tích hợp** — Giữ sửa lỗi cục bộ, thay kiểm thử dựa vào thời gian, xử lý đoạn bị cắt và đo tốc độ trước khi gộp.

### P-20261213-06 — "Mở sổ tay"/"Sổ tay" không chuyển trang + câu nhắc sai sót trong Note

- **Hoàn tất (13/12)** — Nguyên nhân: `MailWatch` (P-20261213-04) gắn `key={session.user.id}`, trùng key với trang đang hiện (`Landing`, `MailWorkspace` cũng dùng id người dùng) trong cùng mảng con của `App`. React không gỡ trang cũ: bấm "Mở sổ tay"/"Sổ tay" đổi hash `#notes` nhưng trang chủ vẫn ở đó, trang mới chèn chồng. Sửa: bỏ key của `MailWatch` (`App.tsx`; effect đã chạy lại theo `userId`). Thêm `<p class="ai-disclaimer">NoteStudy có thể mắc sai sót. Hãy kiểm tra thông tin quan trọng.</p>` cuối khung chính của Note (hiện ở cả Hỏi đáp và Ôn tập).
- **Kiểm tra** — Chrome headless riêng (hồ sơ tạm, phiên Supabase giả, API giả) qua CDP: trước sửa tái hiện lỗi + cảnh báo "two children with the same key"; sau sửa Trang chủ→Sổ tay, Hộp thư→Sổ tay, Note→Sổ tay, "Mở sổ tay" đều chuyển đúng, không còn cảnh báo; ảnh chụp hai thẻ Note có câu nhắc. `tsc` sạch, `npm run build` OK (dist đã cập nhật). Chưa thử với tài khoản thật.

### P-20261213-04 — Tự đồng bộ thư Gmail và báo thư mới

- **Yêu cầu** — Hộp thư học tập tự đồng bộ, thư mới tự được thông báo trong hệ thống (không phải bấm "Đồng bộ thư").
- **Hiện trạng** — `POST /mail/sync` chỉ chạy khi bấm nút trên trang Hộp thư; mỗi lượt đọc tối đa 10 thư (`more` báo còn thư); không có khái niệm thư chưa xem.
- **Cách làm** — Chỉ sửa frontend, không đổi API: `frontend/src/mail/mailSync.ts` giữ một lượt đồng bộ chung (nút và nền dùng chung, không chạy chồng), bộ theo dõi nền khi đã đăng nhập (5 giây sau khi mở, rồi 5 phút/lần khi tab hiển thị, chạy bù khi quay lại tab), mốc "đã xem" là id thư lớn nhất lưu theo người dùng trong localStorage (lần đầu chỉ đặt mốc). Báo: huy hiệu trên mục "Hộp thư", hộp thông báo "Có N thư mới" ở mọi trang, nhãn "Mới" trong danh sách. Lỗi 403/404/409/503 (chưa kết nối, hết hạn, Google chặn, máy chủ chưa cấu hình) thì dừng theo dõi đến khi tải lại trang.
- **Đã làm (13/12)** — `frontend/src/mail/mailSync.ts` (lượt đồng bộ chung `syncMailbox`, `watchMail`, mốc đã xem `takeMailbox`/`markMailSeen`, mô hình đọc thư nhớ trong localStorage), `frontend/src/mail/MailNotice.tsx` (`MailWatch`: chạy theo dõi + vùng `role=status` hiện "Có N thư mới" với nút "Xem thư"/"Để sau"), `App.tsx` gắn `MailWatch` cho mọi trang khi đã đăng nhập, `AppNav.tsx` huy hiệu số thư mới, `MailWorkspace.tsx` dùng lượt chung, nhận thư đọc ở nền (giữ sửa việc cần làm chưa lưu), đánh dấu đã xem khi mở Quản lý thư, `MailList.tsx` nhãn "Mới". Không đổi backend. `tsc --noEmit` sạch, `vite build` OK, trang chủ tải không lỗi mới (chỉ favicon 404 có sẵn).
- **Sửa theo yêu cầu (13/12)** — người dùng muốn bỏ hẳn nút "Đồng bộ thư": đồng bộ chỉ còn chạy nền. Đã gỡ nút; trang Hộp thư hiện trạng thái (`role=status`: "Đang đọc thư mới…" / "Đồng bộ lần cuối …" + "tự đọc thư mới mỗi 5 phút khi đang mở") và lỗi của lượt nền (store giữ `syncing`, `error`). Mở trang Hộp thư đồng bộ ngay (trừ khi vừa chạy < 1 phút); lưu bộ lọc người gửi đồng bộ ngay. Lượt không có thư mới chỉ cập nhật giờ đồng bộ, không tải lại hộp thư. Chỉ dừng hẳn khi 403/404/409 (503 có thể là Google tạm lỗi nên vẫn thử lại). Bộ theo dõi cũ không xóa nhầm lối gọi của bộ mới khi đổi người dùng. `tsc` sạch, `vite build` OK.
- **Quyết định (13/12)** — người dùng chọn giữ đồng bộ trong trình duyệt, không làm đồng bộ phía máy chủ. Lý do: app còn chạy trên máy cá nhân; đồng bộ phía máy chủ cần khóa `service_role` (bỏ qua RLS) và tốn thêm cho cả người không dùng app. Xem lại khi triển khai cho nhiều người dùng (khi đó: chỉ đồng bộ người dùng hoạt động gần đây, giới hạn số thư mỗi chu kỳ, bật trả phí Gemini).
- **Giới hạn** — chỉ đồng bộ khi NoteStudy đang mở trên trình duyệt (chưa có tác vụ nền phía máy chủ); hai tab cùng mở có thể cùng đọc một thư (lưu trùng bị bỏ qua nhờ `ignore_duplicate`, nhưng tốn gọi mô hình hai lần); mỗi thư mới tốn một lần gọi mô hình đã chọn.
- **Bước tiếp theo** — thử thật trên trình duyệt khi người dùng đăng nhập: chờ lượt nền 5 giây, kiểm tra huy hiệu, thông báo, nhãn "Mới", và lượt bấm nút khi lượt nền đang chạy.

### P-20261213-05 — Cây chức năng sau đăng nhập

- **Hoàn tất** — Đã thay trang 1 của [PDF](output/pdf/NoteStudy-System-Architecture.pdf) và [ảnh 2160 px](output/pdf/NoteStudy-1.png). Cây từ đăng nhập qua trang chủ đến Hộp thư và Sổ tay, mỗi nhánh 5 nhóm chức năng. Đã kiểm tra PDF đủ 3 trang và xem ảnh trang 1 sau khi xuất.

### P-20261213-04 — Sơ đồ hệ thống theo người xem

- **Hoàn tất** — [PDF 3 trang](output/pdf/NoteStudy-System-Architecture.pdf) và ảnh NoteStudy-1/2/3.png trong cùng thư mục. Đối chiếu giao diện, FastAPI, graph, lưu trữ và Gmail. Đã kiểm tra số trang, trích xuất chữ và xem từng trang qua Poppler. Đây là sơ đồ theo mã nguồn, chưa kiểm tra triển khai thực tế.

### P-20261213-03 — adaptive-v5 + chunk xuyên trang + sửa lỗi (Claude giao, Codex sửa)

- **Vai trò** — Claude chia việc, giao Codex (`codex exec --sandbox read-only`, Codex trả bản vá; xem Hạ tầng Codex), chạy pytest + eval rồi mới duyệt. Codex sửa mã.
- **Mốc cần vượt (v2, NoOp rerank, 12/12)** — Socket S01–S20 18/20, recall 91%; WorkspaceAI W01–W17 14/17, recall 97%, MRR 0,65. Điều kiện đạt mỗi bước: pytest pass, eval Ollama `qwen3:4b` Socket ≥ 18/20 và WS ≥ 14/17, không câu nào đạt → hỏng mà chưa giải thích.
- **Cách đo** — Eval chạy trên dump dựng từ PDF gốc (`C:/Users/Khiem/Downloads/Report Socket .pdf`, `WorkspaceAI_Report_Template_Cover.pdf`) qua đúng `IngestService` của app, nên v2 và các bản sau đo cùng một cách, không cần Supabase. Eval ép `OLLAMA_CHAT_MODEL=qwen3:4b` qua biến môi trường (`.env` đang để `qwen3:8b` cho thử nghiệm của người dùng, không sửa). Reranker như app (Cohere có key). Ollama chạy từ `H:\Ollama\ollama.exe serve` với `OLLAMA_MODELS=H:\Ollama\models`.
- **Bước 0** — Đang làm: dựng dump v2 + chạy mốc. Việc tải lại hai tệp trong Note "Mạng máy tính" cần phiên đăng nhập của người dùng trên app: Claude không tự làm được.
  - Xong: `evals/build_dump.py` (Codex, t0a) dựng dump qua `IngestService` với repository giả, test `tests/test_build_dump.py`; pytest 231 passed.
  - **Vướng (13/12 02:10):** Gemini báo hết hạn mức embedding trong ngày (`Gemini daily quota exhausted`) khi dựng dump v2 → chưa dựng dump, chưa chạy eval được. Hạn mức reset nửa đêm giờ Thái Bình Dương (~15:00 giờ VN). Làm trước các phần không cần Gemini.
- **Hạ tầng Codex** — Sandbox `workspace-write` của Codex trên Windows lỗi `helper_unknown_error: setup refresh had errors` (cả lệnh tối thiểu); `read-only` chạy được. Cách làm: Codex chạy read-only, trả một bản vá `git diff`; Claude `git apply --check`, áp, chạy pytest/eval. Codex chạm giới hạn sử dụng lúc 02:21 (mở lại 02:30).
- **Danh sách lỗi bước 3** (từ rà soát P-20261213-02, đã đối chiếu mã; trạng thái: chưa sửa)
  - R1 tick 1 tệp → tìm vector cả Note (`retrieval/supabase_store.py:154`). R2 `english_query` trùng câu gốc xóa hết danh sách (`graph/builder.py:440`). R3 bảng số liệu bị lọc như mục lục (`ingest/adaptive_chunker.py` `is_contents_page_chunk`). R4 kiểm số liệu: dấu âm/thập phân, "năm" = 5 (`graph/citations.py:71-110`). R5 nêu 2 tên tệp vẫn lấy tệp thứ 3 (`graph/builder.py:341`). R6 tóm tắt > ngân sách lô bỏ tệp (`graph/builder.py:83`). R7 câu hỏi cũ trong lịch sử không cắt, vượt `num_ctx` (`graph/builder.py:194`). R8 glossary "HUST" bị kiểm địa danh loại (`graph/citations.py:43`). R9 mindmap bỏ tệp rút khái niệm lỗi (`graph/study.py:240`). R10 ngưỡng rerank áp lên điểm RRF khi Cohere lỗi (`graph/builder.py:485`). R11 khử trùng ý dùng chung mọi tệp (`graph/builder.py:623`). R12 tên khái niệm chưa escape trong prompt ôn tập (`graph/study.py:150,266`).
  - B1 `/ask` 401 lúc lưu làm mất đáp án (`api/account_routes.py:289`). B2 lập chỉ mục nền dùng JWT của request. B3 duyệt thư không gắn bản đã đọc (`api/mail_routes.py:550`, `frontend/src/api.ts:170`). B4 ngày thư theo UTC trong prompt (`graph/mail.py:76`). B5 trùng tên tệp báo "khớp nhiều tệp" cả với câu viết lại (`graph/document_scope.py:44`).
  - F1 hỏi khi danh sách tệp chưa tải → gửi không `doc_ids` (`frontend/src/NoteWorkspace.tsx:173-185`). F2 tick việc trong thư ghi đè nhau. F3 lịch sử ôn tập về muộn xóa bài mới. F4 đính kèm lỗi một phần không cập nhật UI.
  - Ảnh hưởng eval: R2, R3, R4, R7, R8, R10, R11 đổi kết quả hỏi đáp → sửa sau khi đo xong bước 1–2 và đo lại. Còn lại không ảnh hưởng eval.
  - **Đang sửa (13/12 03:05, trong lúc chờ Gemini):** Codex t3a = R1, R5, R6, R9, R12; t3b = B1–B5; t3c = F1–F4. Đối chiếu lại trước khi giao: R1 nhánh một scope gửi `filters.doc_id` gốc (None); B1 hết hạn phiên ném `HTTPException(401)` không phải `NoteStudyError`; B2 đã tự phục hồi (bản `indexing` quá 15 phút về `queued`) nhưng mất công lập chỉ mục → sửa ở frontend: làm mới phiên khi còn < 15 phút; B5 lỗi "khớp nhiều tệp" ném cả khi `strict=False`.
  - **Vướng (13/12 03:10):** cả ba lượt Codex chạm giới hạn sử dụng, chưa có bản vá; mở lại 07:31. Người dùng giao (13/12): khi Codex hết lượt thì Claude tự làm cả phần sửa mã; khi Codex có lại thì dùng `-m gpt-6.2-sol -c model_reasoning_effort="high"`; xong trước 9:00 14/12. Đã hủy lịch chạy lại.
  - **Đã sửa (Claude, 13/12 sáng) — 14 lỗi không ảnh hưởng eval**, mỗi lỗi có test hỏng khi gỡ bản sửa (đã thử gỡ từng bản):
    - R1 `supabase_store` nhánh một scope dùng `scopes[0]` (test `test_one_ticked_document_is_searched_alone`). R5 nêu ≥ 2 tên tệp → `doc_ids` = các tệp đó, cả hỏi đáp lẫn tóm tắt (`tests/test_notes.py`). R6 nhiều tệp hơn số lô → mỗi tệp 1 lô (vượt ngân sách vài lượt gọi thay vì bỏ tệp; lô không trộn tệp vì ý tưởng được chia theo `batch[0].doc_id`). R9 tệp rút khái niệm lỗi vẫn góp đoạn trải đều sau các khái niệm. R12 escape tên/định nghĩa khái niệm + câu "cũng là dữ liệu" trong 3 prompt ôn tập.
    - B1 bắt cả `HTTPException` (chỉ 401) khi lưu `/ask` và `/study`. B2 `frontend/src/auth.ts` làm mới phiên khi còn < 15 phút. B3 `DraftApprove.updated_at` bắt buộc = phiên bản trang đang hiển thị, khác → 409; frontend gửi `updated_at` của bản vừa lưu. B4 `VIETNAM_TIME` + `local_time()` trong `graph/mail.py`: giờ gửi thư trong cả 3 prompt và ngày gốc tính hạn theo UTC+7 (sửa luôn chuỗi thiếu `f` trong test cũ). B5 `strict=False` bỏ qua tên trùng thay vì báo lỗi.
    - F1 chưa tải xong thư viện thì không gửi câu hỏi (báo đang tải/tải lỗi, giữ câu hỏi). F2 thay đổi việc của một thư xếp hàng, mỗi lần gửi danh sách mới nhất, lỗi chỉ hoàn tác thay đổi của nó. F3 lịch sử ôn tập gộp theo id. F4 đính kèm lỗi giữa chừng vẫn cập nhật thẻ nháp, thông báo lỗi giữ qua lần dựng lại thẻ (`notices` ở `MailDrafts`).
    - Kiểm tra: pytest **313 passed**, `tsc` sạch, `vite build` đạt. Frontend chưa có test tự động; F1–F4 mới kiểm bằng kiểu + đọc luồng, chưa thử trên trình duyệt.
  - **Đã sửa (Claude) — 7 lỗi ảnh hưởng eval**, mỗi lỗi có test hỏng khi gỡ bản sửa; eval đo riêng sau bước 1–2 (worktree theo từng mốc nên sửa trước không lẫn kết quả):
    - R2 chỉ bỏ danh sách của `english_query` khi nó khác câu gốc và câu viết lại (trước: router lặp lại câu hỏi tiếng Anh → bỏ luôn danh sách của câu hỏi, ra `insufficient_context`). R3 `is_table_of_contents` (chỉ dùng ở `select_context`; `is_contents_page_chunk` giữ nguyên cho bước nối trang nên **không đổi chunking/phiên bản**): ngoài dạng dòng, cần thêm từ mục lục, dấu chấm dẫn, nhãn đánh số/Figure/Table, hoặc ≥ 5 số trang không giảm. Trên 2 PDF thật: mọi đoạn mục lục vẫn bị loại như trước; "Nhóm A | 12…" giữ lại.
    - R4 `_number_key`: "2,5"/"2.5" → "2.5" (thập phân khi sau dấu không đủ 3 chữ số), giữ dấu âm ở claim, bằng chứng "-6" vẫn đỡ "6"; "năm" không tính là 5 khi là năm (năm 2026, năm học, hằng năm…).
    - R7 câu hỏi cũ trong lịch sử cắt ở 2.000 ký tự (test cũ cố ý giữ câu hỏi 2.000 ký tự nguyên vẹn để viết lại câu nối tiếp; trường hợp xấu nhất 40.000 → 10.000 ký tự).
    - R8 kiểm địa danh coi bản dịch glossary của chunk là bằng chứng ("HUST" → "… Hà Nội"). R10 `rerank_scored` trong state: ngưỡng rerank chỉ áp khi điểm do reranker chấm (không áp cho NoOp hay khi Cohere lỗi). R11 khử trùng ý tóm tắt theo từng tệp (test `test_notes` tóm tắt 3 tệp trước chỉ ra 1 tệp).
    - pytest **327 passed**, `tsc` sạch. Bản vá: scratchpad `steps/step3b_all.patch`.
- **Kế hoạch eval (13/12 03:30)** — worktree trong scratchpad: `v2tree` = HEAD (+ `evals/build_dump.py`), `v5tree` = HEAD + `steps/step1_v5.patch`, `v6tree` = HEAD + `steps/step2_v6_t2b.patch`; v7 = thư mục làm việc (bước 3). `run_in.py` chạy mã của worktree nhưng giữ thư mục hiện tại (đọc `.env` ở `H:/NoteStudy`, không chép khóa). Dump v7 dùng lại dump v6 (bước 3 không đổi chunking). `eval_pipeline.sh` chờ hạn mức Gemini (thử 10 phút/lần), dựng dump v2/v6/v5 cho từng PDF vào `H:/NoteStudy_diag/v5work/`, rồi eval v2 → v7 → v5 → v6 (`qwen3:4b`, Cohere, 1 lượt; sau đó lặp 3 lượt các câu đổi kết quả).
- **Codex review** — hẹn 07:33 (sau khi Codex có lại lượt): `gpt-6.2-sol`, effort high, đọc lại toàn bộ bản sửa bước 3 (`codex-tasks/t3r.md`), chỉ báo lỗi thật + bản vá.
- **Codex review xong (13/12 11:20)** — máy ngủ từ ~07:10 nên review chạy lúc 11:14. 13 lỗi, nhận 11 (bản vá `codex-tasks/t3r.out.md`; trước khi áp: `steps/step3c_before_t3r.patch`):
  - B1 lưu ôn tập xong mà bước dọn lịch sử lỗi → không còn báo id 0 (tách hai khối try). B3 sửa thư có điều kiện `updated_at` (409 nếu tab khác vừa sửa), duyệt kèm `attachment_ids` đang hiện, thêm `GET /mail/drafts/{id}`. B2 chỉ làm mới token cho 3 lệnh lập chỉ mục, ngưỡng ≤ 90% thời hạn token. B5 giữ chỗ tên mơ hồ để "Bài" không khớp tệp khác. F2 hàng đợi task gửi danh sách mới nhất, lỗi thì quay về bản server đã nhận. F3 bỏ trùng id khi thêm bài mới. F4 tải lại thư khi đính kèm lỗi giữa chừng, thông báo hiện cả khi thẻ còn mở.
  - R2 câu phụ trùng `english_query` không bị bỏ. R4 `0.125` ≠ `125`, `1.234,50` = `1234.5`, "4 năm" không phải số 5. R7 cắt sau khi escape. R8 glossary chỉ dùng khi trả lời tiếng Việt. R9 chia chỗ theo tệp (`_share_overview_batches`), prompt mindmap nói rõ tệp không có khái niệm.
  - **Không nhận:** R3 (Codex bỏ luật "≥5 số trang không giảm" — luật này bắt đúng phần mục lục bị cắt sang chunk sau của WorkspaceAI; bảng số tăng dần ≥5 dòng là đánh đổi chấp nhận). R4 phần dấu: vẫn cho "-6 °C" làm bằng chứng cho "6" vì câu tiếng Việt viết "âm 6 độ".
  - Thêm test cho R2 (câu phụ) và B1 (dọn lỗi); kiểm đột biến: R3 (mức graph), B5, R4, R8, R2, B1 đều hỏng khi bỏ bản sửa. pytest **334 passed**, `tsc` sạch, `vite build` OK.
- **Eval 13/12 11:20** — Gemini embedding hết hạn mức ngày (`EmbedContentRequestsPerDayPerUserPerProjectPerModel-FreeTier` 1000, tính theo project nên khóa mới cùng project không giúp). Người dùng muốn xong 13h: cần khóa ở project khác hoặc bật billing. `eval_pipeline4.sh` (task nền) dựng dump và eval từng mốc, v7 trước, thử lại 2 phút/lần, đọc lại `.env` mỗi lần.
- **Migration 012** — Supabase MCP đã nối (project `tdmkwcntlnkrkoybnbuj`); hai RPC hiện tại khớp 012 trừ `page_end`. Lệnh áp bị từ chối ở hộp xác nhận → chưa áp, chờ người dùng. 13/12 ~12:55 người dùng đồng ý bằng lời ("có") nhưng lệnh `apply_migration` lại bị từ chối ở hộp xác nhận → vẫn chưa áp. Lần 3 (sau khi người dùng đăng nhập server `supabase` của dự án) vẫn "declined": phiên VS Code này chưa nạp công cụ của server dự án nên lệnh vẫn đi qua connector claude.ai; nhiều khả năng connector tự từ chối vì có `drop function` (lệnh phá hủy cần xác nhận mà client này không hiện được). **13/12: người dùng tự chạy 012 trong SQL Editor; Claude kiểm (chỉ đọc): cả hai hàm trả `page_end`, thân dùng `coalesce(c.page_end, c.page_number)`, security invoker, search_path như 012, anon không có quyền, authenticated có — đã áp.**
- **Eval v7 (13/12 12:37, khóa mới)** — 32/37: Socket **19/20** (đạt), WorkspaceAI **12/17** (chưa đạt 14). Hỏng: S05 (bỏ tên khung file_*), W03 (viết công thức LaTeX `100 \times` nên regex `100\s*(×|times)` không khớp — định dạng), W04 (chỉ liệt kê tên trạng thái tiếng Anh → kiểm `language` sai), W09, W13 (thiếu "40 test frontend", hỏng cả ở baseline 12/12). Cohere 429 một lần (W09, rơi về thứ tự RRF).
  - **R13 (W09)** — mọi claim bị loại `figure_not_in_cited_chunks figure=1`: model viết "Giai đoạn 1: …" nhưng chunk v6 của trang 25 tách theo mục đánh số, chunk "4. Verify each claim in two stages…" không có số 1. HEAD cũng loại như vậy (không do R4); lộ ra vì chunk nhỏ hơn. Sửa: `missing_figures` bỏ số sau "giai đoạn/bước/step/phase/stage" (nhãn thứ tự, như `_LIST_PREFIX`).
  - So với v2 cùng cấu hình Cohere (`reports/eval-history/eval_*_cohere_1212.jsonl`): Socket v2 hỏng S05, S10 → v7 chỉ S05 (S10 sửa được). WS v2 hỏng W03, W09, W13 → v7 hỏng W03, W04, W09, W13: chỉ **W04** đổi đạt→hỏng (trả lời toàn tên trạng thái tiếng Anh nên trượt kiểm `language`; ý đạt 6/6, context recall 0,5 vì trang 28 rơi khỏi top 8 — vấn đề W04 đã biết). R13 sửa W09 nhưng **chưa eval lại**. pytest 337 passed.
  - **Vướng 12:38** — khóa mới cũng gói miễn phí 1000 request/ngày, hết khi đang dựng dump v2 WS. Pipeline thử lại 2 phút/lần. Cần sau đó: chạy lại W04, W09 (và S05, W03, W13) 3 lượt trên v7 + eval v2/v6/v5.
  - **Chạy lại v7 (13/12 13:07, khóa mới)** — S05/W03/W04/W09/W13 ×3: 0/15, câu trả lời giống nhau giữa các lượt. S05 thiếu tên frame; W03 đúng nội dung nhưng viết LaTeX `100 \times` (lỗi regex chấm); W04 trả đúng 6 trạng thái nhưng chỉ là tên enum tiếng Anh nên trượt kiểm ngôn ngữ (lỗi bộ chấm); W13 thiếu "40 test frontend"; W09 từ chối vì mọi claim bị loại `figure=1`.
    - **R14** — nguyên nhân W09: model đánh số liệt kê trong câu "(1) … (2) …", số 1 bị coi là số liệu. `graph/citations.py` thêm `_INLINE_ITEM`: "(n)"/"n)" đứng sau đầu dòng, khoảng trắng hoặc dấu câu và trước một từ là nhãn, bỏ trước khi so số; "f(1)" vẫn được kiểm. Test thêm 3 ca vào `test_stage_numbers_are_labels_not_figures`; bỏ dòng sửa → 2 fail. pytest **341 passed**. W09 chạy lại ×3: **3/3 đạt**.
  - **So v2 cùng điều kiện (13/12 13:14)** — dump v2 dựng lại, cùng qwen3:4b + Cohere, 1 lượt: v2 **32/37** (trượt S05, S10, W03, W09, W13 → Socket 18/20, WS 14/17). v7: Socket **19/20** (chỉ S05), WS 13/17 (W03, W04, W09, W13); với R14 thì W09 đạt 3/3 → WS **14/17**, bằng v2. Đổi đạt→trượt duy nhất: W04 — câu trả lời đúng đủ 6 trạng thái nhưng chỉ toàn tên enum tiếng Anh nên trượt kiểm ngôn ngữ của bộ chấm (không phải lỗi nội dung). S10 trượt→đạt. Chưa chạy lại cả bộ 37 câu sau R14.
  - **Sửa bộ chấm (13/12 15:20, người dùng yêu cầu)** — (1) `evals/run_eval.py` `language_of` đoán ngôn ngữ trên phần văn xuôi: bỏ danh sách Nguồn/Sources, trích dẫn `[file, trang …]` và tên mã viết hoa (DRAFT, DELIVERY_UNKNOWN); không còn chữ thì xét cả câu. Test thêm bằng đúng câu trả lời H15 và W04; đặt lại cách cũ → 1 fail. (2) `evals/questions.yaml` W03 nhận `100 \times`/`\cdot` LaTeX. pytest **370 passed**. Chấm lại câu trả lời đã lưu, không câu nào đạt→trượt: v2 Socket 18/20, WS **15/17** (trượt S05, S10, W09, W13); v6 19/20, 12/17; v7 19/20, **15/17** (S05, W09, W13), W09 đạt 3/3 sau R14 → ước tính 16/17; bộ mới **35/36** (chỉ C207 thiếu ý). Còn lại là lỗi nội dung thật: S05 (thiếu tên frame), W13 (thiếu "40 test frontend"), C207.
  - **Bước 0 xong (13/12 15:25)** — người dùng tải lại 2 file trong Note "Mạng máy tính" qua backend cổng 8000. Supabase: cả hai `ready`, `adaptive-v6:800:120:0:0`; Report Socket 29 chunk (4 xuyên trang), WorkspaceAI 114 chunk (12 xuyên trang), không chunk nào thiếu `page_end` — khớp kiểm ngoại tuyến. Lần đầu một file lỗi `account_index_failed` do Gemini 429 (hai file nhúng song song ngay sau khi hạn mức đặt lại; hết 4 lần thử), người dùng bấm thử lại thì xong. Log cũng có các `POST /mail/sync` 200 (tự đồng bộ chạy) và một loạt 401 lúc 14:02 với note id giả `11111111-…` (một client chưa đăng nhập/kiểm thử, không phải người dùng).
  - **Sửa 429 khi lập chỉ mục (13/12 15:40)** — nguyên nhân: 2 file nhúng song song (mỗi file 4 lô × 32 đoạn) vượt giới hạn/phút gói miễn phí; các lô thử lại cùng lúc và hết 4 lần → file lỗi. `retrieval/retry.py` `with_retries` thêm `rate_limit_retries` (ngân sách riêng cho 429); `retrieval/gemini_clients.py`: sau một 429 theo phút, mọi yêu cầu của client chờ hết thời gian Gemini yêu cầu (mặc định 20 s) để các lô không dội lại cùng lúc; `embed_texts` (lập chỉ mục, chạy nền) được 8 lần thử cho 429 (~8 phút), `embed_queries` và chat giữ 3 lần. 429 theo ngày vẫn báo lỗi ngay. Test: đồng hồ giả `FakeClock`, `test_a_rate_limit_pauses_every_parallel_batch`, `test_indexing_outlasts_a_long_rate_limit_but_questions_do_not`; bỏ từng phần sửa → test tương ứng fail. pytest **372 passed**. Backend khởi động lại (không có file đang lập chỉ mục).
  - **Trích dẫn bấm được (đã có sẵn)** — `AnswerContent.tsx`: nhãn trích dẫn là nút "Xem đoạn trích gốc", bấm thì mở mục nguồn, tô và cuộn tới đúng đoạn (`passages` = nội dung chunk) dùng cho ý đó; `passages` được lưu cùng lịch sử hỏi đáp (`test_passages_are_saved_and_old_answers_without_them_still_load`).
  - **Dọn** — đã xóa worktree v2tree, v5tree, v6tree (`git worktree remove`), stash@{0} của người dùng vẫn còn.
  - **Chạy lại cả bộ 37 câu với R14 + bộ chấm mới (13/12 15:15)** — qwen3:4b, Cohere, dump `adaptive-v6`, 1 lượt: **34/37** — Socket **19/20** (S05), WS **15/17** (W08, W13). W09 đạt. W08 trượt vì model chỉ viết 1 ý (không có claim nào bị loại, không do R14); chạy lại W08 ×3: **3/3 đạt** → dao động sinh câu trả lời. So v2 cùng bộ chấm (18/20, 15/17): **đạt điều kiện dừng** (Socket ≥ 18, WS ≥ 14, không câu nào đạt→trượt có nguyên nhân chưa giải thích). Còn trượt thật: S05, W13 (cả v2 cũng trượt).
  - **Eval bộ mới (13/12 15:07)** — dump Lịch sử (176 chunk), Chương 1, Chương 2 (`adaptive-v6`), qwen3:4b + Cohere, 1 lượt, có R14: **34/36**; truy xuất: trang mong đợi có trong ngữ cảnh 100% (MRR 0.78). Theo loại: fact 17/17, multi 4/4, why 3/3, abstain 3/3, follow_up 2/2, summary 2/2, english 2/3, procedure 1/2. Trượt: H15 — câu trả lời tiếng Anh đúng (189 nước) nhưng tên file tiếng Việt trong trích dẫn làm bộ kiểm ngôn ngữ tính là tiếng Việt (lỗi bộ chấm: nên bỏ phần trích dẫn/nguồn trước khi đoán ngôn ngữ); C207 — chỉ nêu phép đổi biến, thiếu "dời gốc về tâm" và "nhân r" (trả lời thiếu ý thật). C206 (trang 38–39) đạt, trích dẫn "trang 27–28" của C207 cho thấy chunk xuyên trang hoạt động. Lưu ý: `evals/run_eval.py` đang được sửa song song ở nơi khác (thêm `--report`, `citation_metrics`); Claude không đụng vào.
  - **Bộ eval mới (13/12 12:50)** — người dùng thêm 3 PDF: sổ tay "Cẩm nang kiến thức Lịch sử 12 cho học sinh mất gốc.pdf" (48 trang, nhiều bảng), bài giảng "Chuong 1.pdf" (Hàm nhiều biến, 107 slide) và "Chuong 2.pdf" (Tích phân kép, 41 slide). `evals/questions.yaml` thêm 36 câu (H01–H16, C101–C111, C201–C209; đủ loại fact/multi/why/procedure/follow_up/abstain/english/summary), tổng 73. Mỗi ý `must` đã đối chiếu với text trang trích bằng `ingest.pdf_extractor` (trừ câu tiếng Anh). Lưu ý: phân số trong slide bị trích thành "5 24", "8 3" nên C205/C206 nhận cả hai dạng; C206 cần trang 38–39 (thử chunk xuyên trang). Ba câu abstain có `must_not` đã kiểm không có trong tài liệu.
    - `evals/run_eval.py`: bỏ qua (có in tên) câu của tài liệu không có dump, để chạy riêng Socket+WS hay riêng bộ mới đều được (trước đây KeyError). Test mới `test_question_file_is_well_formed` (id không trùng, kind hợp lệ, regex biên dịch được, câu tìm kiếm có `pages`); thử đột biến id trùng và regex hỏng → test fail. pytest **338 passed**.
    - Pipeline `scratchpad/eval_pipeline5.sh` (nền): chờ quota → dump Chương 2 → chạy lại v7 S05/W03/W04/W09/W13 ×3 → dump Lịch sử, Chương 1 → eval 36 câu mới (qwen3:4b, Cohere). PDF tên sạch ở `H:/NoteStudy_diag/v5work/docs/`. **Chưa có kết quả** — quota Gemini vẫn hết lúc 12:50.
- **Bước 1 (adaptive-v5)** — Codex t1: `_HEADING` chỉ nhận số mục ngắn; chữ hoa thành tiêu đề khi ≥ 2 từ, không mở bằng "(" hay số, không kết thúc bằng dấu câu, không phải header lặp (≥ 3 trang và ≥ 30% số trang); câu đánh số mở vùng structural nhưng không đặt tiêu đề; vùng structural giữ dòng nối tiếp (W09); tiêu đề mang sang trang sau (trừ .pptx); `_index_text` (tiêu đề + nội dung) cho embedding và BM25, `content` giữ nguyên; phiên bản `adaptive-v5`. pytest 251 passed.
  - So cấu trúc ngoại tuyến (không nhóm ngữ nghĩa) trên PDF thật: Socket v2 30 chunk/25 có tiêu đề → v5 29/29; "6. Những khó khăn gặp phải và giải pháp" mang sang p10 (S12). WorkspaceAI 122 → 122 chunk, nhưng phát hiện 3 lỗi của v5, giao Codex t1c: (1) câu bắt đầu bằng số thập phân ("3.15 giây…", "2.5 GB…") thành tiêu đề; (2) tiêu đề chương số La Mã ("IV. Development Process") không được nhận nên "3.2.3 Algorithm Design…" lan p24–p33 (36 chunk); (3) tiêu đề bìa chữ hoa "BÁO CÁO CUỐI KỲ" mang sang p2–p5 (14 chunk).
  - Codex t1c sửa cả 3: câu số thập phân không còn là tiêu đề; nhận chương La Mã (`IV.`); tiêu đề chữ hoa không mang qua trang (chỉ tiêu đề có số mục/`#`/Chương… mới mang). pytest 267 passed. So ngoại tuyến v5: Socket 29 chunk, "6. Những khó khăn…" mang sang p10; WorkspaceAI 120 chunk, p2–p4 không tiêu đề, 3.2.3 chỉ p24–28, "IV. Development Process" p29–33. Bản vá lưu: scratchpad `steps/step1_v5.patch`. **Chưa eval** (chờ Gemini).
- **Bước 2 (adaptive-v6, chunk xuyên trang)** — Mỗi chunk ghi `page_number` (trang bắt đầu) và `page_end` (trang kết thúc).
  - Codex t2a: chỉ PDF, vùng văn bản nối qua tối đa 3 trang khi trang sau không mở bằng tiêu đề, không nối qua bảng/vùng cố định/trang mục lục; bỏ header lặp và số trang ở mép; `page_end` tính theo vị trí ký tự trong vùng; `chunk_index` đếm theo trang bắt đầu; phiên bản `adaptive-v6`. Claude sửa tay `tests/test_batched_index.py`: test tiêu đề mang sang trang dùng `notes.docx` (PDF giờ nối trang nên tiêu đề nằm trong cùng chunk) và kiểm `adaptive-v6:`. pytest 282 passed.
  - Kiểm trên PDF thật phát hiện nối sai phần đầu (bìa → mục lục → danh mục hình → danh mục bảng; số trang La Mã "i", "ii" không bị bỏ) → Codex t2a2 sửa: không nối trang mục lục/danh mục, nhận số trang La Mã, trang sau mở bằng dòng ngắn viết hoa từng từ coi là tiêu đề. pytest 302 passed. So ngoại tuyến v6: Socket 29 chunk, 4 chunk xuyên trang (p4–5 ×2, p8–9, p9–10); WorkspaceAI 114 chunk, 12 xuyên trang, đều trong cùng mục. Còn nhỏ: số trang "19" ở giữa chunk p22–23 vẫn còn (chỉ cắt ở mép vùng), không ảnh hưởng truy xuất.
  - Codex t2b: `page_end` đi hết đường truy xuất (`RetrievedChunk`, RPC, BM25, RRF, rerank, chọn ngữ cảnh, trích dẫn "trang 5–6"/"pages 5–6", ôn tập, eval tính recall theo khoảng trang, frontend). Migration mới `sql/012_chunk_page_end.sql`: tạo lại `ns_search_vector`, `ns_list_chunks` trả thêm `coalesce(page_end, page_number)`, giữ nguyên thân hàm, quyền như 004. Backend đọc `row.get("page_end")` nên vẫn chạy khi chưa áp 012 (khi đó trích dẫn chỉ ghi trang bắt đầu). Claude bỏ hunk BLUEPRINT ngoài phạm vi trong bản vá Codex và sửa tay `frontend/src/api.ts` `documentLocation`: khoảng trang không còn viết hoa giữa câu ("file.pdf, trang 5–6"). pytest **305 passed**, `tsc --noEmit` sạch. Bản vá lưu: `steps/step2_v6_t2b.patch`.
  - **Đã áp 012 lên Supabase** (13/12, người dùng chạy trong SQL Editor; đã kiểm). **Chưa eval** (chờ Gemini).

### P-20261213-02 — Rà soát lỗi hiện tại (Claude + Codex): RAG, backend, frontend

- **Trạng thái** — Xong rà soát (13/12/2026), chưa sửa mã. Claude review tay + Codex `codex exec --sandbox read-only`; phát hiện của Codex đã đối chiếu với mã.
- **Kiểm tra** — `pytest -q` 230 passed, `tsc --noEmit` sạch. Tái hiện bằng script (scratchpad): (1) tick 1 tệp → `match_chunks_vector` gửi `filter_doc_id=None` (BM25 lọc đúng); (2) router trả `english_query` = câu hỏi tiếng Anh trên tài liệu tiếng Việt → RRF nhận 0 danh sách, `insufficient_context`; (3) bảng "Nhóm A | 12…" 3 dòng bị `is_contents_page_chunk` coi là mục lục; (4) 12 tệp, budget Ollama 10 → 2 tệp 0 lô; (5) "năm 2026" trong nguồn cho qua claim "5 giai đoạn".
- **Ưu tiên sửa** — RAG: lọc vector theo `_scopes` (`retrieval/supabase_store.py:154`), chỉ bỏ `english_query` khi khác câu gốc/câu viết lại (`graph/builder.py:440`), siết `is_contents_page_chunk` để không loại bảng số liệu. Sau đó: `/ask` lưu lỗi 401 vẫn trả đáp án, frontend chặn hỏi khi danh sách tệp chưa tải, kiểm số liệu (dấu, thập phân, "năm"), nhiều tên tệp → `doc_ids`, tóm tắt >budget tệp.
- **Đã bác bỏ** — BM25 tải lại corpus mỗi truy vấn (đã cache trong `AccountIndex`); `ValueError` trong study gây 500 (client bọc thành `ExternalServiceError`); `doc_ids=[]` mở rộng toàn Note (`min_length=1`).
- **Tiếp theo** — Chờ người dùng chọn mục cần sửa. Hai tệp trong Note "Mạng máy tính" có thể còn chỉ mục `adaptive-v4`: tải lại trước khi đo eval.

### P-20261213-01 — Khảo sát tăng tốc lập chỉ mục

- **Trạng thái** — Đã đọc mã và đối chiếu các số đo cũ; chưa sửa mã hoặc cấu hình.
- **Đã xác nhận** — Embedding đoạn đã chia lô 32, tối đa 4 lô đồng thời (`ingest/service.py`). Embedding câu phục vụ chia đoạn ngữ nghĩa vẫn chờ tuần tự từng vùng, ngân sách tối đa 80 câu (`ingest/adaptive_chunker.py`). Ghi Supabase tuần tự từng lô 25 đoạn, vector 1536 chiều (`retrieval/supabase_store.py`, `.env`). Số đo tháng 12 trong P-20261207-06 từng ghi nhận mạng tải lên 0,7–1 Mbit/s; không phải số đo hiện tại.
- **Hướng đề xuất** — Đo riêng trích xuất, chia đoạn/embedding câu, embedding đoạn, ghi từng lô và thời gian thử lại; sau đó ưu tiên gom embedding câu và chồng thời gian tạo embedding với ghi lô. Giữ nguyên chunker, số chiều và kết quả truy xuất trước khi cân nhắc thay đổi có ảnh hưởng chất lượng.
- **Kiểm tra / tiếp theo** — Chỉ rà soát tĩnh, chưa chạy benchmark hoặc gọi dịch vụ thật. Nếu triển khai: dùng skill Ponytail, thêm đo thời gian trước rồi đo lại trên cùng tệp; chưa thể cam kết hệ số tăng tốc.

### P-20261212-06 — Điền tài liệu luồng hỏi đáp và kiểm thử

- **Hoàn tất 13/12/2026** — [QA_FLOW.md](QA_FLOW.md) đủ 10 mục theo nhãn phân công, sơ đồ, lớp, hàm, đầu vào, đầu ra và ca kiểm thử. Đã đối chiếu quan hệ file_id, bước hoàn tất chỉ mục, lịch sử chung giữa các provider và nhánh quay về RRF khi Cohere lỗi dịch vụ.
- **Kiểm tra** — 158 ca qua trong 14 tệp pytest, 57 liên kết tồn tại, 2 ví dụ JSON hợp lệ. Chưa thử dịch vụ thật hoặc trình duyệt. Không còn bước nào trong phạm vi tài liệu.

### P-20261212-05 — Kiểm tra lại luồng hỏi đáp

- **Đã đối chiếu** — Tại `74bd9f6`, nạp mới `api.main` chọn Cohere `rerank-v3.5`. Vector và BM25 lấy tối đa 20 đoạn mỗi truy vấn, RRF k=60 giữ 20, Cohere xếp lại toàn bộ ứng viên rồi lọc mục lục và chọn tối đa 8. Chưa có nhánh quay về RRF nếu Cohere lỗi sau các lần thử lại.
- **Hoàn tất** — `pytest -q` đạt 229/229. Kiểm thử Cohere dùng phản hồi giả lập. Chưa gọi lại Cohere thật trong lượt này. Không còn bước nào trong phạm vi rà soát.

### P-20261212-05 — Cohere lỗi thì dùng thứ tự RRF

- **Trạng thái:** đã sửa, chưa commit · 2026-12-12.
- **Lý do:** eval với key Cohere dùng thử: W11, W12 lỗi hẳn (`cohere_rerank rate limited after 4 attempts`) vì `rerank_candidates` không bắt lỗi.
- **Đã làm:** `graph/builder.py` `rerank_candidates` bắt `ExternalServiceError` (429, quá thời gian chờ, 5xx sau `with_retries`), ghi log `rerank_skipped` và xếp bằng `NoOpReranker` (thứ tự RRF). Không thêm ghi chú cho người dùng: chất lượng như khi chưa có Cohere. Lỗi khác của reranker cục bộ vẫn báo lên như trước. Test `test_a_failed_reranker_falls_back_to_the_rrf_order` (hỏng khi bỏ phần bắt lỗi). `SYSTEM_FLOWS.md` 5.x bước 5, `ARCHITECTURE.md` bảng kỹ thuật.
- **Kiểm tra:** `tests/record_run.py` 230 passed, frontend pass, lần chạy `20261212T143600Z`.
- **Còn lại:** vẫn chờ khoảng 3–4 s cho các lần thử lại trước khi chuyển; muốn bỏ thì giảm `max_retries` riêng cho Cohere.

### P-20261212-04 — Gỡ prompt riêng theo provider

- **Trạng thái:** đã gỡ, chưa commit · 2026-12-12. Người dùng xác nhận không dùng.
- **Đã làm:** `prompts/loader.py` về bản trên `main` (`load_prompt(name)`); bỏ `prompt_profile` ở `retrieval/ollama_client.py` và tham số `profile`/`router_profile` trong `graph/builder.py`; bỏ 2 test trong `tests/test_routing.py`; sửa `ARCHITECTURE.md`, `SYSTEM_FLOWS.md`, README eval-history. Hành vi không đổi: chưa có tệp `prompts/*.<provider>.md` nào.
- **Kiểm tra:** `tests/record_run.py` 229 passed, frontend pass, lần chạy `20261212T142638Z`.

### P-20261212-03 — Tên frame snake_case bị vẽ thành công thức

- **Trạng thái:** đã sửa, chưa commit · 2026-12-12.
- **Lỗi (app, exchange 153):** "(frame file_start)" hiện thành công thức nghiêng ($file_s tart$); "(frame file_end). B" bị gộp thành một công thức. Văn bản mô hình trả về không có `$`; `frontend/src/looseMath.ts` coi token có `_` là công thức vì `CODE_NAME` không nhận dấu ngoặc hoặc ngoặc kép bao quanh.
- **Sửa:** `CODE_NAME` nhận `(`, `[`, `"`, `'` ở đầu và `)`, `]`, `"`, `'` ở cuối; phần tách bỏ các dấu đó. `(x_i)`, `a_n`, `Σ_{i=1}^m f(x_i)` vẫn là công thức.
- **Kiểm tra:** script tự kiểm 6 ca bằng `node --experimental-strip-types` (bản cũ hỏng 3 ca, đúng như ảnh); frontend chưa có bộ test nên script để ngoài repo. `tests/record_run.py` 231 passed, frontend pass, lần chạy `20261212T141238Z`.

### P-20261212-02 — Thử Cohere rerank trên chỉ mục v2

- **Trạng thái:** đã đo, chưa commit · 2026-12-12. Người dùng đặt `COHERE_API_KEY` trong `.env` (app tự dùng Cohere khi có key).
- **Đã làm:** `evals/run_eval.py` chọn reranker như `api/main.py` (trước chỉ Local/NoOp).
- **Kết quả (Ollama `qwen3:4b`):** W 14/17 như NoOp, MRR 0,65 → 0,95; S 18/20 lượt đầu. Lặp 3 lượt: sửa W08, S10, S12; làm hỏng W09, S05 (đủ trang, chỉ đổi thứ tự ngữ cảnh). Thời gian trung vị +1,7 s. Chi tiết: `reports/eval-history/README.md`, mục Cohere.
- **Rủi ro:** key dùng thử bị 429 sau vài câu liên tiếp; khi đó câu hỏi lỗi hẳn vì graph không quay về thứ tự RRF.
- **Gemini trên các câu còn hỏng:** `gemini-3.1-flash-lite` + Cohere đạt W08, W09, W13, S05, S12 (2/2 mỗi câu) trên cùng ngữ cảnh: đó là lỗi của `qwen3:4b`. Còn W03 (regex chấm không nhận `\times`) và S10 (trang 6 ngoài top 8). `eval_gemini_cohere_fails_1212.jsonl`.
- **qwen3:8b + Cohere (người dùng yêu cầu thử):** tải `qwen3:8b` vào `H:\Ollama\models`; `.env` vẫn `qwen3:4b`. W **17/17**, S **17/20** (S05 0/3, S10 0/3, S06 hỏng 1 lượt); trung vị 5,9–6,8 s; 6,2 GB VRAM. Chi tiết: README mục qwen3:8b.
- **Bước tiếp theo (chờ người dùng):** khi Cohere lỗi thì dùng thứ tự RRF (sửa `rerank_candidates`), hoặc bỏ key; S05/W09 cần sửa prompt (giữ tên định danh, gộp chunk cùng trang).

### P-20261212-01 — Chunker adaptive-v3/v4: tiêu đề mục qua trang và trong văn bản tìm kiếm

- **Trạng thái:** **đã hoàn tác về `adaptive-v2`** theo yêu cầu người dùng (2026-12-12): v4 W 13/17 kém bản cũ 14/17. Giữ lại thay đổi route tải lại (PDF có chỉ mục cũ được lập lại). Phần dưới là lịch sử thử nghiệm.
- **Lý do (dữ liệu Supabase):** S12 hỏng vì `Report Socket` p10:c0 ("Mất gói UDP…") tiếp nối mục "6. Những khó khăn gặp phải và giải pháp" ở trang 9 nhưng `section_title` = null, nên có trong 20 ứng viên mà rơi khỏi top 8. `section_title` chỉ được ghi, không nơi nào đọc. Nhận diện tiêu đề nhầm câu "192.168.73.255. Hai gói…" và nhiều câu đánh số ("1. Establish scope. Resolve…"). p5:c3 (S07) đã đạt từ chỉ mục v2, không còn là ví dụ.
- **Đã làm:**
  - `ingest/adaptive_chunker.py`: `_HEADING` chỉ nhận số mục ngắn (`\d{1,2}`, cấp con `.[1-9]\d?`) nên IP, năm, số thập phân đầu dòng không còn là tiêu đề; câu đánh số (không qua `_is_heading_line`) vẫn mở vùng nhưng không đặt `title`; `chunk_pages_adaptive` mang tiêu đề sang phần đầu trang sau (trừ `.pptx`).
  - `ingest/service.py`: `_index_text` đặt tiêu đề mục lên đầu văn bản đem embed và tách từ BM25; `content` giữ nguyên cho LLM và trích dẫn. Phiên bản chỉ mục `adaptive-v3`.
  - `tests/test_adaptive_chunker.py`: 4 test mới (IP/năm/thập phân, mang tiêu đề qua trang và không qua slide, `_index_text`, câu đánh số không thành tiêu đề).
- **Kiểm tra:** `pytest` 235 passed; `tests/record_run.py` (pytest + tsc + vite build) đạt, lần chạy `20261212T105546Z`. Chưa chạy eval: cần lập chỉ mục lại.
- **Lập lại chỉ mục khi tải lại (cách 2, người dùng chọn):** `api/account_routes.py` bỏ điều kiện chỉ DOCX/PPTX, nên PDF đang `ready` có phiên bản chỉ mục cũ cũng về `queued` khi tải lại. Test tải lại trong `tests/test_account_routes.py` chạy cho cả PDF và DOCX. `SYSTEM_FLOWS.md` mục 5.1, 5.4 đã sửa. `pytest` 235 passed. Rủi ro: lô ghi đầu xóa chunk cũ, lập lại lỗi thì tệp ở `error` tới khi thử lại; mỗi lần tải lại tệp cũ tốn quota embedding.
- **Lập lại thật (2026-12-12):** người dùng tải lại `Report Socket .pdf` trong Note "Mạng máy tính" (file `257c9579…`): giữ nguyên id, `adaptive-v3`, 29 chunk (trước 30). Kiểm tra trên Supabase: p10:c0 có `section_title` "6. Những khó khăn gặp phải và giải pháp" và `term_freqs` có "khó", "khăn"; tiêu đề giả "192.168.73.255…" đã mất; p4:c0, p5:c0, p7:c0, p9:c0 nhận đúng tiêu đề mục của trang trước. Bản trong Note ";" (`0103587e…`) còn `adaptive-v2`, dùng làm mốc. Eval S01–S20 (Ollama `qwen3:4b`) trên hai dump cùng tệp, chỉ khác chunker: **v2 18/20 → v3 19/20**, recall ngữ cảnh 91% → 98%. Chạy lặp 3 lượt cho S05, S10, S12 (kết quả ổn định cả 3 lượt): S12 FAIL → pass (ctx 0,5 → 1,0), S10 FAIL → pass, **S05 pass → FAIL**. S05 ("các bước truyền tệp qua TCP") vẫn có đủ trang 8 trong ngữ cảnh, nội dung chunk bảng p8:c1 giống hệt v2; mô hình liệt kê đúng các bước nhưng bỏ cột tên frame (`file_ready`, `file_chunk`, `file_end`, `file_ack`), tức lỗi ở bước sinh câu trả lời khi thứ tự/thành phần ngữ cảnh đổi (v3: p8, p8, p6, p6, p11, p10, p7, p4; v2 có p3 thay p7). Kết quả: `reports/eval-history/eval_socket_v2_1212.jsonl`, `eval_socket_v3_1212.jsonl` và mục mới trong README.
- **Eval WorkspaceAI (2026-12-12):** người dùng tải `WorkspaceAI_Report_Template_Cover.pdf` vào Note "Mạng máy tính" (file `72b53728…`, `adaptive-v3`, 140 chunk; dump cũ `chunks_workspace_v7.json` 122 chunk). W01–W17: **14/17 → 14/17**, recall ngữ cảnh 97% → 100%, MRR 0,65 → 0,77. Lặp 3 lượt: **W09 pass 3/3 → FAIL 3/3**, W13 0/3 → 1/3 (dao động, có lượt sai ngôn ngữ), W02/W07 như nhau. Kết quả: `eval_ws_v7_1212.jsonl`, `eval_ws_v3_1212.jsonl` và mục README.
- **Sửa hồi quy W09 → `adaptive-v4`:** nguyên nhân do chính thay đổi v3: câu đánh số không đặt `title` nên các dòng xuống dòng sau bước đánh số thành `recursive` và bị tách khỏi dòng mở bước (122 → 140 chunk). `_partition` giữ vùng là `structural` khi `strategy == "structural"` dù không có tiêu đề; phiên bản chỉ mục `adaptive-v4`; thêm test `test_a_numbered_step_keeps_its_wrapped_lines_in_one_chunk`. `pytest` 236 passed; `tests/record_run.py` đạt, lần chạy `20261212T114359Z`. Chưa đo lại eval trên chỉ mục v4.
- **Eval adaptive-v4 (2026-12-12):** lập lại thật trong "Mạng máy tính" (WorkspaceAI `e06c405e…` 122 chunk, mất 8 phút 16 giây; Socket `688dd1f4…` 29 chunk, 61 giây). W **13/17** (v3 14/17), recall 93%, MRR 0,80; S **19/20** như v3. Lặp 3 lượt: W09 3/3, W13 3/3, S10/S12 3/3, S05 0/3; **W04, W05 0/3 (v3 3/3)**: trang p28/p15 có trong 20 ứng viên nhưng rơi khỏi top 8 vì số chunk các trang khác đổi. Lỗi mới thấy (có từ v3): dòng chữ hoa ngắn thành tiêu đề giả rồi lan qua trang và vào văn bản tìm kiếm: "(UI)." 15 chunk, "BÁO CÁO CUỐI KỲ" 14, "APPROVED." 5. Kết quả: `eval_ws_v4_1212.jsonl`, `eval_socket_v4_1212.jsonl`, mục README.
- **Hoàn tác (2026-12-12):** `ingest/adaptive_chunker.py` bỏ regex số mục ngắn, điều kiện `_is_heading_line` khi đặt `title`, điều kiện `strategy == "structural"` và mang tiêu đề qua trang; `ingest/service.py` bỏ `_index_text`, phiên bản về `adaptive-v2`; bỏ 5 test v3/v4; test tải lại dùng phiên bản giả `adaptive-v1`. Giữ phần có từ trước (`_is_heading_line` cho `is_heading_only`, `is_contents_page_chunk`). `pytest` 231 passed; `tests/record_run.py` đạt, lần chạy `20261212T123920Z`. Hai tệp trong "Mạng máy tính" đang ở `adaptive-v4`: tải lại sau khi khởi động lại backend sẽ lập lại về v2.
- **Bước tiếp theo (nếu thử lại):** chỉ làm lại việc mang tiêu đề qua trang khi đã chặn tiêu đề giả chữ hoa ("(UI).", "APPROVED.", header lặp mỗi trang) và đo W04/W05. Việc khác: S05 (giữ tên định danh trong bảng ở prompt), cân nhắc bước 4 (chồng 150 + 50 ký tự ở ranh giới trang, chỉ PDF), bỏ tick/xóa bản WorkspaceAI trong "Mạng máy tính" sau eval; `SYSTEM_FLOWS.md` 7.5 còn ghi lưu lỗi làm hỏng yêu cầu.

### P-20261211-03 — Giữ đáp án hỏi đáp khi lưu `ns_exchanges` lỗi

- **Trạng thái:** đã sửa, chưa commit (nhánh `fix/ask-history-save-failure`).
- **Đã làm:**
  - `api/account_routes.py`: `POST /notes/{id}/ask` bắt `NoteStudyError` khi ghi `ns_exchanges`, ghi log `account_ask_save_failed` và trả `NoteExchange` với `id=0` (giống luồng ôn tập).
  - `frontend/src/NoteWorkspace.tsx`: câu trả lời `id=0` lấy id nháp để không trùng khóa, kèm dòng cảnh báo chưa lưu.
  - `tests/test_account_routes.py`: thêm ca lưu lỗi vẫn trả 200 với `id=0`.
- **Kiểm tra:** `pytest` 168 qua; `tsc` và `vite build` qua. Chưa thử giao diện trên trình duyệt.
- **Test mới (P-20261211-03):** `tests/test_ask_history.py` (tích hợp `/ask`: lưu được, lưu lỗi 400/403/404/500/503 vẫn trả đáp án `id=0`, lỗi graph không bị che, lịch sử cùng provider, câu hỏi trống, phiên sai); `tests/test_mail_units.py` (đơn vị: `_due`, `draft_digest`, `_file_name`, `mime_message`, `gmail_upload`). Kiểm tra đột biến: gỡ bản sửa thì 8 test thất bại, có bản sửa thì 203 test qua.
- **Minh chứng:** `python tests/record_run.py --note "..."` chạy pytest, `tsc` và `vite build`, lưu vào `reports/test-history/<giờ UTC>_<commit>/` (junit.xml, pytest.txt, frontend.txt, summary.json) và thêm một dòng vào `reports/test-history/history.csv`. Frontend chưa có framework test, chỉ kiểm tra kiểu và build.
- **Việc tiếp theo:** commit và mở PR.
- **Đã áp dụng trên Supabase:** `sql/011_hardening_and_mail_fixes.sql`. Hai bảng cũ `documents`/`document_chunks` chưa xóa (thao tác bị từ chối).

### P-20261211-02 — Gia cố bảo mật, CSDL, hoàn thiện Feature 3 (Hộp thư) & đồng bộ tài liệu

- **Trạng thái** — Hoàn tất · nhánh `feat/hardening-mail-polish` · 2026-12-11 (UTC+7).
- **Yêu cầu** — Rà soát và xử lý dứt điểm toàn bộ thiếu sót còn lại của dự án và Feature 3 trên nhánh mới, đảm bảo không lỗi/conflict khi chạy hoặc deploy.
- **Đã làm**:
  - **Bảo mật & vận hành (`api/app.py`, `config/settings.py`, `.env.example`, `api/mail_routes.py`)**: Mã hóa `refresh_token` Gmail bằng Encrypt-then-MAC (`enc:v1:...`, không thêm dependency ngoài) khi cấu hình `MAIL_TOKEN_ENCRYPTION_KEY`, tương thích ngược với token plaintext cũ; thêm Security Headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`) và `Cache-Control: private, no-store` cho cả `/notes` lẫn `/mail`; hỗ trợ `TRUST_PROXY_HEADERS` cho origin/redirect phía sau reverse proxy HTTPS; thêm `GET /health` và cờ `ENABLE_DOCS`.
  - **CSDL & RLS (`sql/011_hardening_and_mail_fixes.sql`, `tests/account_rls.sql`)**: Ràng buộc khóa ngoại ghép `(reply_to, user_id)` giữa `ns_mail_drafts` và `ns_mails` (`on delete set null (reply_to)`); bổ sung kiểm thử RLS cô lập và cascade cho 5 bảng mới (`ns_study`, `ns_mail_accounts`, `ns_mails`, `ns_mail_drafts`, `ns_mail_attachments`).
  - **Feature 3 (Hộp thư)**: Tự phục hồi bản nháp kẹt ở `sending` quá 5 phút sang `unknown` khi mở hộp thư; tăng timeout đọc/lưu tệp đính kèm bản nháp lên 120 s (`api/account_store.py`, `api/mail_routes.py`); hỗ trợ phân trang `nextPageToken` (tối đa 2 trang / 200 thư trong 60 ngày); nâng cấp `POST /mail/ask`, `graph/mail.py`, `prompts/mail_ask.md` và `MailAssistant.tsx` sang hỏi đáp nhiều lượt kèm chuỗi lịch sử hội thoại; thêm nút xuất lịch `.ics` trong `MailDeadlines.tsx`; thêm giao diện thêm/xóa hạn nộp thủ công trên từng thư trong `MailList.tsx`.
  - **Tài liệu**: Cập nhật đồng bộ `README.md`, `SUPABASE.md`, `SYSTEM_FLOWS.md` cho toàn bộ migration `004`–`011` và các tính năng mới.
- **Kiểm tra** — `.venv/bin/pytest -q`: **168 passed** (gồm 5 bài kiểm thử mới cho mã hóa token, phân trang sync, hỏi nối tiếp nhiều lượt, `/health` + security headers + proxy origin, và phục hồi bản nháp kẹt `sending`); `tsc --noEmit && vite build` đạt; `git diff --check` đạt. Chưa chạy `tests/account_rls.sql` trên Supabase thật vì chưa có khóa trong `.env`.
- **Bước tiếp theo** — Người dùng điền `.env`, chạy `sql/011_hardening_and_mail_fixes.sql` trên Supabase SQL Editor, kiểm thử trực tiếp trên trình duyệt rồi commit/merge nhánh `feat/hardening-mail-polish` khi sẵn sàng.

### P-20261211-01 — Thiết kế lại giao diện theo mẫu ChronoTask (Dribbble)

- **Trạng thái** — Hoàn tất · 2026-12-11 (UTC+7).
- **Yêu cầu** — Lấy bố cục, màu, component từ mẫu ChronoTask để thiết kế lại toàn bộ giao diện; không đổi chức năng và tên dự án (vẫn là NoteStudy).
- **Đã làm** — Chỉ đổi giao diện, không đụng backend/API. Token mới trong `styles.css`: nền xám nhạt `#f5f5f6`, thẻ trắng bo 28px đổ bóng mềm, chữ gần đen, một màu hành động xanh `#1a6cf0`, cam cho icon/hạn sắp tới, cyan cho khung sản phẩm, nền chấm bi `--dots`, chữ Reddit Sans (thay Mona Sans/Geist Mono; đã đo trong trình duyệt: Red Hat Display của mẫu và Figtree thiếu dấu kép tiếng Việt như ệ ơ ư ạ, Reddit Sans và Be Vietnam Pro đủ, Reddit Sans gần nét mẫu hơn). Thanh trên trắng tràn mép (`.app-header::before`), nav dạng tab viên thuốc trên nền xám, nút phụ trắng đổ bóng. `Landing.tsx` + `landing.css` viết lại: hero khung chấm bi có thẻ nổi (ghi chú vàng, hạn nộp, tài liệu, định dạng), nhãn pill, ba ý có đường kẻ, cửa sổ sản phẩm trên khung cyan, bento 4 thẻ, lưới tile định dạng/dịch vụ, thẻ hỏi đáp, phần cuối sáng với chữ NoteStudy lớn. `mail.css`/`MailEntry`: dải đầu và khối trang chủ sáng, danh sách hạn trên nền cyan.
- **Kiểm tra** — `tsc`, `vite build`, `pytest` 159 passed. Xem bằng Edge headless: Landing 1440 và 500 px, trang chủ đã đăng nhập, Note (hỏi đáp, ôn tập), Hộp thư, dùng trang thử tạm với dữ liệu giả (đã xóa). Chưa xem: hộp thoại đăng nhập, quiz/flashcard/mindmap có dữ liệu, tab Soạn thư, giao diện ≤390 px trên máy thật.
- **Chỉnh lần 2 (2026-12-11)** — Trang chủ khi đăng nhập chỉ còn phần giới thiệu: bỏ khối Hộp thư và danh sách NoteStudy khỏi `Landing`, xóa `mail/MailEntry.tsx` và CSS `.mail-entry`; nút "Mở sổ tay" dẫn tới `#notes`, danh sách Note và Hộp thư chỉ mở từ thanh chức năng. Lưới "Định dạng" dùng logo SVG thật trong `frontend/src/assets/logos/` (Gmail, Google, Gemini, Ollama từ bộ `logos` CC0; PDF, Word, PowerPoint từ bộ `vscode-icons` MIT; Google Classroom từ `simple-icons`); thay "Thư LMS" bằng Google Classroom. Rê chuột: ô nổi lên, phóng to, bóng phát sáng theo màu thương hiệu, logo xoay nhẹ, các ô còn lại mờ đi; có hiệu ứng vào khi tải và tắt khi giảm chuyển động.
- **Viết lại câu chữ (2026-12-11)** — Văn bản Landing, màn trống của Note, màn kết nối Gmail và mô tả danh sách Note viết lại theo giọng nói tự nhiên: câu ngắn, bỏ kiểu liệt kê khuôn mẫu, nói rõ việc cụ thể. FAQ Hộp thư sửa lại cho đúng với tính năng soạn/gửi thư (chỉ gửi sau khi người dùng duyệt bản nháp), khớp với câu ở màn kết nối. Không đổi chức năng, tên hay lời nhắc gửi cho mô hình.
- **Bước tiếp theo** — Xem thử các màn còn lại trên dữ liệu thật và chỉnh chi tiết nếu cần.

### P-20261209-03 — Tài liệu các luồng xử lý end-to-end

- **Trạng thái** — Hoàn tất · 2026-12-09 (UTC+7).
- **Yêu cầu** — Tạo một file Markdown mô tả các luồng xử lý của hệ thống từ đầu đến cuối.
- **Đã làm** — Tạo `SYSTEM_FLOWS.md`: kiến trúc, lưu trữ, xác thực, quản lý Note, ingest và phục hồi tác vụ nền, Hybrid RAG, tóm tắt nhiều lô, ôn tập, OAuth/đồng bộ/hỏi đáp Gmail, xóa dữ liệu, bảng API, lỗi và giới hạn. Đối chiếu trực tiếp mã backend/frontend/SQL, ghi rõ BM25 tính ở Python, Gmail chưa phân trang và giới hạn kiểm tra trích dẫn.
- **Kiểm tra** — Tài liệu 390 dòng, 78 liên kết nội bộ đều tồn tại, không có ký tự thay thế do lỗi Unicode; đối chiếu bảng API với toàn bộ route tài khoản/Gmail; `git diff --check` đạt. Không chạy lại test ứng dụng vì chỉ thêm tài liệu, không sửa mã hoặc cấu trúc DB; chưa xác minh tích hợp dịch vụ thật trong lượt này.
- **Bước tiếp theo** — Không còn trong phạm vi yêu cầu. Cập nhật tài liệu khi luồng xử lý thay đổi.

### P-20261209-02 — Hộp thư học tập (Gmail) có trợ lý AI

- **Trạng thái** — Đang làm · 2026-12-09 (UTC+7).
- **Yêu cầu** — Không gian riêng, tách khỏi hỏi đáp tài liệu: người dùng tự chọn Gmail để kết nối; hệ thống gom thư LMS, giáo viên, trường; AI tóm tắt, rút hạn nộp/lịch thi, trả lời câu hỏi về thư.
- **Kế hoạch** — (1) Kết nối Gmail bằng Google OAuth, quyền `gmail.readonly` (chỉ đọc; không xin quyền gửi/xóa), bộ lọc người gửi do người dùng sửa. (2) Đồng bộ thư khớp bộ lọc, mỗi thư được AI tách: loại (LMS/giáo viên/trường/khác), môn, tóm tắt, việc kèm hạn; người dùng sửa/đánh dấu xong được. (3) Hỏi đáp trên hộp thư, trích dẫn từng thư (người gửi, ngày). (4) Bản tin: danh sách hạn sắp tới + nút "Tóm tắt tuần này". (5) Sau: đưa tệp đính kèm vào Note, thêm hạn vào Google Calendar.
- **An toàn** — Nội dung thư luôn là dữ liệu, không phải lệnh (prompt injection); trợ lý không có công cụ nào, không gửi thư; ngắt kết nối thì thu hồi token ở Google và xóa toàn bộ thư đã lưu. Refresh token lưu trong bảng có RLS (chỉ chủ tài khoản đọc), chưa mã hóa thêm.
- **Đã làm (bước 1–4)** — `sql/007_study_mail.sql`; `graph/mail.py` (`read_mail`: tách loại/môn/tóm tắt/việc, bỏ ngày không đọc được hoặc lệch quá 1 năm; `answer_mail_question`: 60 thư mới nhất theo tóm tắt + toàn văn 4 thư gần câu hỏi nhất, chỉ giữ mã thư có thật); `prompts/mail_extract.md`, `mail_ask.md`; `api/mail_routes.py` (`GET /mail`, `POST /mail/connect`, `PUT /mail/senders`, `DELETE /mail`, `POST /mail/sync` 10 thư mỗi lượt, 60 ngày, `PATCH /mail/messages/{id}`, `POST /mail/ask`), gắn trong `api/main.py`; frontend `MailWorkspace.tsx` (route `#mail`, nút "Hộp thư học tập" ở danh sách NoteStudy), `main.tsx` giữ mã Google trước khi Supabase đọc URL; proxy Vite thêm `/mail`; `.env.example`, SUPABASE.md.
- **Kiểm tra** — `pytest -q` 114 passed (`tests/test_mail.py`: đọc thư HTML + đính kèm, lọc ngày, thư không thể đóng khối untrusted, trích dẫn chỉ thư có thật, đồng bộ chỉ thư mới theo bộ lọc, từ chối redirect lạ); `tsc`, `npm run build` đạt. Chưa chạy thật với Google/Supabase (chờ người dùng cấu hình).
- **Thiết kế lại (2026-12-09)** — Hộp thư tách thành `frontend/src/mail/` (`MailWorkspace` điều phối, `MailConnect`, `MailDeadlines`, `MailAssistant`, `MailList`, `format.ts`, `mail.css`): dải tối có tài khoản + đồng bộ, cột trái hạn nộp tô màu theo độ gấp (≤1 ngày đỏ, ≤3 ngày cam), cột phải trợ lý + thư lọc theo loại. Chung: token `--accent-2` (cam ấm), `--deep-ground`, nền gradient nhẹ, nút gradient, bong bóng câu hỏi màu teal, tab dạng viên thuốc, thẻ nâng 2px khi rê chuột (tắt khi reduced-motion). Landing: hero nền tối, chữ "trích dẫn nguồn" gradient, thẻ hạn nộp nổi trong ảnh sản phẩm, 3 thẻ tính năng (Hỏi đáp, Ôn tập, Hộp thư) + hàng số liệu, FAQ thêm câu về hộp thư. Đã xem bằng trình duyệt ở 1440 và ~500 px (dữ liệu giả, harness tạm đã xóa); `tsc`, build, 114 test đạt.
- **Tách lối vào hộp thư (2026-12-09)** — Trang chủ khi đăng nhập: khối tối riêng `mail/MailEntry.tsx` (đã kết nối: số việc + 3 hạn gần nhất, nút "Mở hộp thư"; chưa kết nối: lời giới thiệu, nút "Kết nối Gmail") đặt trên khối "NoteStudy của bạn" (thêm dòng nhãn và mô tả); bỏ nút hộp thư khỏi tiêu đề danh sách Note.
- **Mốc dừng 2026-12-09 (UTC+7)** — Người dùng đã cấu hình Google (Gmail API, scope, Test users, redirect URI `http://127.0.0.1:8000` và `:5173` không có `/` cuối; app đã sửa để gửi đúng như vậy), có khóa trong `.env`, SQL 005/006/007 đã có trên Supabase. Kết nối Gmail thật thành công (1 tài khoản trong `ns_mail_accounts`), đã đồng bộ 1 lần nhưng 0 thư vì bộ lọc mặc định (`edu`, `edu.vn`, `classroom.google.com`, `instructure.com`) không khớp thư nào trong 60 ngày. Toàn bộ thay đổi hộp thư + thiết kế lại giao diện CHƯA commit.
- **Bước tiếp theo** — Người dùng sửa bộ lọc người gửi theo trường/giảng viên thật rồi đồng bộ; sau đó kiểm tra thư đọc về, chất lượng tách hạn nộp (Ollama và Gemini) và câu trả lời trợ lý; commit khi người dùng yêu cầu. Sau đó: bước 5 (đính kèm → Note, Google Calendar), cân nhắc mã hóa refresh token.
- **Bước tiếp theo (cũ)** — Người dùng làm phần dưới; sau đó thử kết nối thật, đồng bộ với Ollama và Gemini, xem giao diện; rồi bước 5 (đính kèm → Note, Google Calendar), cân nhắc mã hóa refresh token.
- **Cần người dùng làm** — Tạo OAuth Client (Web) trên Google Cloud Console, bật Gmail API, thêm redirect URI `http://127.0.0.1:8000` và `http://127.0.0.1:5173` (không có dấu `/` cuối), thêm Gmail của mình vào Test users; ghi `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` vào `.env`; chạy `sql/007_study_mail.sql` trong Supabase SQL Editor.

### P-20261209-01 — Chất lượng nguồn Word và PowerPoint so với PDF

- **Đã sửa trong workspace** — DOCX nhận cấp tiêu đề theo outline của đoạn và style kế thừa. Tệp Socket dùng style ID `2` và `3` cho Heading 1/2. Trước sửa, 73 mục tạo ra 79 đoạn; sau sửa, 17 mục tạo ra 28 đoạn khi chia cục bộ. Hai tiêu đề kênh TCP/UDP hiện nằm cùng phần giải thích. PPTX đọc tiêu đề biểu đồ và ghép tên chuỗi, nhãn hạng mục, giá trị theo chỉ số điểm trong dữ liệu lưu trong slide, kể cả khi thiếu giá trị giữa chuỗi.
- **Kiểm tra** — 110 test đạt. Chạy Ollama thật `qwen3:4b` với BM25 cục bộ, kho trong bộ nhớ, không gọi Supabase/Gemini. Cùng câu hỏi về số gói tin theo buổi, cả ba bản PDF (văn bản), DOCX (bảng), PPTX (biểu đồ cột) đều trả sáng 8, tối 21, dẫn đúng trang/mục/slide. Với DOCX Socket thật, câu hỏi về vai trò từng kênh trả đúng TCP cho lệnh, phản hồi, trạng thái phiên; UDP cho dữ liệu tệp.
- **Áp dụng** — Tệp mới dùng bộ trích xuất mới. Sau khi backend nạp mã mới và Supabase đã có migration 006 của lần sửa trước, tải lại cùng tệp Office trong Note sẽ lập lại chỉ mục cũ tại chỗ. Kiểm thử API mô phỏng xác nhận giữ mã tệp và bỏ qua lần tải tiếp theo sau khi đã nâng phiên bản. Chưa kiểm tra trên Supabase thật. Số mục Word có thể thay đổi khi nhận ra cấu trúc tiêu đề.

### P-20261208-03 — Trả lời bằng tiếng Việt khi nguồn DOCX bằng tiếng Anh

- **Đã sửa tại workspace · 2026-12-09 (UTC+7)** — Khi cần trả lời bằng tiếng Việt và có nguồn Word, nhắc lại ngôn ngữ sau các đoạn trích. Với ý có trích dẫn DOCX còn nguyên câu tiếng Anh, dịch phần văn bản trước khi kiểm tra trích dẫn, giữ mã đoạn và nguồn gốc. Bổ sung “AI tạo sinh” vào bảng thuật ngữ.
- **Kiểm tra** — 107 test đạt, gồm hỏi đáp chọn cả DOCX/PDF, tóm tắt lẫn hai ngôn ngữ và yêu cầu trả lời tiếng Anh. Chạy Ollama thật `qwen3:4b` trên `Project1_SocketProgramming_2026 (1).docx`, dùng các mục trích trong ảnh cho hỏi đáp và toàn bộ các mục DOCX cho tóm tắt. Trước sửa câu TCP trả 7 ý nguyên tiếng Anh. Sau sửa trả 4 ý tiếng Việt, dẫn mục 8 cho dữ liệu UDP và mục 6 cho điều khiển TCP. Tóm tắt trả 16 ý, không còn cả đoạn giải thích tiếng Anh. Một số từ kỹ thuật và cách dịch ngắn vẫn chưa tự nhiên.
- **Phạm vi xác minh** — Dùng nguồn cục bộ, chưa thử trên giao diện với Note đã đăng nhập. Bản sửa áp dụng cho lượt hỏi mới khi backend nạp mã mới.

### P-20261208-01 — Quiz, flashcard, mindmap từ tài liệu của Note

- **Trạng thái** — Xong, chưa commit; Gemini chưa thử thật (hết quota) · 2026-12-08 (UTC+7).
- **Yêu cầu** — Ý tưởng người dùng nêu 2026-12-06 (đã chờ sửa lỗi xong): từ các tệp đã upload, tạo quiz ôn tập, flashcard và mindmap để dễ ghi nhớ.
- **Thiết kế** — Một endpoint `POST /notes/{id}/study` (`kind`: quiz | flashcards | mindmap, `count`, `chat_provider`, `doc_ids`). `graph/study.py`: lấy đoạn rải đều từ các tệp đang tick (ngân sách `overview_budget` của mô hình), gọi mô hình một lần theo khuôn pydantic, máy chủ bỏ mục có `chunk_id` lạ rồi gắn nguồn (tệp, trang). Quiz: 4 đáp án, máy chủ xáo thứ tự. Mindmap: 2 tầng (nhánh → ý). Chưa lưu vào Supabase. Giao diện: tab "Ôn tập" trong `NoteWorkspace`, kết quả tương tác ngay trên trình duyệt.
- **Đã làm** — `graph/study.py` (`make_study`), `prompts/study_{quiz,flashcards,mindmap}.md`, `GraphService.study`, route `POST /notes/{id}/study` (dùng chung `ready_documents` với `/ask`), `StudyPanel.tsx` + tab "Hỏi đáp | Ôn tập" trong `NoteWorkspace`, CSS cuối `styles.css`. Quiz/flashcard: một lần gọi cho mỗi tệp (chia đều `count`, chạy song song theo `overview_budget.parallel`), một tệp lỗi không làm mất tệp khác; mindmap: một lần gọi chung, 2 tầng. Máy chủ bỏ mục có `chunk_id` lạ, bỏ quiz có đáp án trùng/trống, xáo đáp án, xóa mã "C2" mà mô hình chép vào văn bản. Lời nhắc "viết tiếng Việt" đặt cả cuối nội dung gửi đi vì qwen3:4b theo ngôn ngữ của tài liệu.
- **Kiểm tra** — `pytest -q` 101 passed (`tests/test_study.py` mới, kiểm tra route trong `test_account_routes.py`); `tsc`, `npm run build` đạt. Ollama thật trên note 3 tệp: quiz 5 câu 28 s, flashcard 10 thẻ 15 s, mindmap 5 nhánh 8 s; cả 3 loại có nội dung từ cả 3 tệp, tiếng Việt, không còn lộ mã đoạn. Giao diện xem thử bằng trang tạm với dữ liệu giả (đã xóa): chọn đáp án, lật thẻ, mở mindmap đều đúng.
- **Cập nhật mindmap (2026-12-08)** — Người dùng nhận xét bản đầu chỉ là danh sách. Thay bằng biểu đồ thật `frontend/src/Mindmap.tsx`: nút gốc, nhánh tô màu riêng (8 màu) nối bằng đường cong SVG tính từ vị trí thật của các nút (ResizeObserver), ý chi tiết là thẻ nhạt cùng màu; bấm nhánh để ẩn/hiện, nút "Ẩn chi tiết để tự kiểm tra" cho việc nhớ chủ động; cuộn ngang khi hẹp, khung rộng 1080px khi ở Mindmap. Prompt: ý là cụm từ khóa ≤ 8 từ, 3–5 ý mỗi nhánh. Đã xem bằng trang tạm (đã xóa): bố cục, thu gọn từng nhánh, số trang luôn hiện. Ollama thật: 6 nhánh phủ 3 tệp; tiêu đề gốc đôi khi trống nên giao diện dùng "Nội dung tài liệu".
- **Lưu lịch sử + lật thẻ (2026-12-08)** — Người dùng yêu cầu lưu mọi lần tạo và thêm hiệu ứng lật thẻ. `sql/005_study_history.sql` (bảng `ns_study`: user_id, note_id, kind, result jsonb; RLS `own_rows`; xóa theo Note; không có trigger cập nhật Note). API: `POST /study` lưu rồi trả `StudyEntry{id, created_at, result}` (id 0 = tạo được nhưng lưu lỗi, vẫn trả bài), `GET /notes/{id}/study`, `DELETE /notes/{id}/study/{id}`; giữ 30 mới nhất mỗi Note. Giao diện: danh sách "Đã tạo" theo từng loại (mở lại, xóa có xác nhận), tự mở bài mới nhất sau khi tải lại; bài chưa lưu có cảnh báo. Lật thẻ 3D bằng CSS (600 ms, tôn trọng `prefers-reduced-motion`); đổi thẻ khi đang lật thì thẻ quay về mặt trước rồi mới đổi nội dung. **Việc người dùng cần làm: chạy `sql/005_study_history.sql` trong SQL Editor** (tôi định áp dụng bằng công cụ Supabase nhưng yêu cầu bị từ chối nên chưa chạy, chưa kiểm tra RLS trên DB thật).
- **Giới hạn đã biết** — Điểm quiz và vị trí thẻ không được lưu (chỉ lưu bài đã tạo); temperature 0 nên "Tạo lại" cùng đoạn ra cùng bài; câu hỏi của qwen3:4b đôi khi dễ hoặc mơ hồ; mindmap chỉ đọc ~12 đoạn (Ollama) nên không bao trọn tệp dài.
- **Bước tiếp theo** — Thử Gemini khi có quota; cân nhắc lưu bài ôn tập vào Supabase và đa dạng hóa "Tạo lại" (đổi mẫu đoạn).
### P-20261207-07 — Tóm tắt note lớn: "Lượt này đã đọc 96 đoạn…"

- **Trạng thái** — Đã sửa, Ollama chạy thật đạt, Gemini chưa thử được (hết quota/503), chưa commit · 2026-12-07 (UTC+7).
- **Nguyên nhân** — Tóm tắt đọc tối đa 8 lô × 12 đoạn = 96 đoạn cho mọi mô hình; note Calculus giờ có 3 tệp, 232 đoạn. Ảnh người dùng (Gemini) ghi 86 đoạn vì một lô lỗi 503.
- **Đã làm** — `OverviewBudget` (`retrieval/models.py`): mỗi chat client tự khai báo; mặc định (Ollama) 10 lô × 12 đoạn, 7.600 ký tự, chạy lần lượt (người dùng muốn nâng Ollama "một tí"); `GeminiChatClient.overview_budget` 12 lô × 28 đoạn, 26.000 ký tự, 4 lô cùng lúc (tối đa 336 đoạn). `generate_grounded_answer` chạy các lô qua `asyncio.gather` + Semaphore, ghép kết quả theo thứ tự lô. Bỏ hằng `_OVERVIEW_CHUNK_LIMIT` không dùng.
- **Kiểm tra** — `pytest -q` 95 passed (test mới: 4 lô chạy cùng lúc, ý giữ thứ tự trang; sửa kỳ vọng 96→120 đoạn và chia lô [4, 6]). Ollama thật trên dump 3 tệp: 120/232 đoạn, 10 lô, 73 s, 3 mục đúng 3 tệp. Gemini thật: đọc đủ 232 đoạn thành 10 lô nhưng mọi lô lỗi 503/429 (quota hết, "high demand").
- **Ghi chú** — Vòng import `retrieval` → `interfaces` → `ingest` → `interfaces` có từ trước (HEAD cũng lỗi khi import `retrieval.gemini_clients` đầu tiên); app không bị vì `api.main` import theo thứ tự khác.
- **Bước tiếp theo** — Khi Gemini có quota: chạy `scratchpad/run_overview_p.py calculus3.json gemini`, xem thời gian và lỗi 429 khi 4 lô cùng lúc (gói miễn phí có thể cần giảm `parallel`).

### P-20261208-02 — Sửa lỗi lập chỉ mục tệp dài (mục 4): lưu theo lô

- **Trạng thái** — Đã sửa mã và chạy lại toàn bộ kiểm thử trước khi đưa lên `main` (104 đạt). Chờ áp dụng `sql/006_batched_index.sql` và đo trên Supabase thật · 2026-12-08 (UTC+7).
- **Nguyên nhân** — Xem P-20261207-06: một lần `ns_commit_index` gửi cả tệp; ứng dụng chỉ chờ 25 s (`http_timeout_seconds`) nên 100 đoạn (2,1 MB) đã `ReadTimeout` ở ~1 Mbit/s; trên 500 đoạn thì Supabase hủy lệnh sau 8 s.
- **Đã làm** — `sql/006_batched_index.sql`: `ns_stage_chunks(p_note_id, p_attempt, p_doc_id, p_embedding_model, p_chunks, p_first)` thêm một lô (lô đầu xóa đoạn của lần thử trước; `on conflict do nothing` nên gửi lại lô an toàn; báo lỗi nếu lượt lập chỉ mục không còn hiệu lực) và `ns_finish_index(...)` đánh dấu `ready`, đếm đoạn thực lưu; xóa `ns_commit_index`. `retrieval/supabase_store.py`: lô 25 đoạn (~0,5 MB), thử lại tối đa 3 lần khi 503/504, bỏ `tokens` khỏi dữ liệu gửi (cột `not null` nhận `{}`, không nơi nào đọc), tệp 0 đoạn vẫn gọi lô rỗng để xóa đoạn cũ. `api/account_store.py` ánh xạ sang hai hàm mới. Đoạn đã gửi vô hình với tìm kiếm tới khi tệp `ready` (các hàm tìm lọc `status = 'ready'`).
- **Kiểm tra** — `pytest -q` 104 passed (`tests/test_batched_index.py` mới; mock route cập nhật; `tests/account_rls.sql` đổi sang hai hàm mới, chưa chạy trên DB). Còn phải làm: chạy 006 trên Supabase, rồi `scratchpad/measure_app_timeout.py 100 300 500 1000` (dùng timeout 25 s thật) để xác nhận.
- **Bước tiếp theo** — Người dùng chạy 006 → khởi động lại backend → tải thử tệp dài; tôi chạy script đo.

### P-20261207-06 — Đo mục 4: lưu chỉ mục tệp lớn bằng một lần `ns_commit_index`

- **Trạng thái** — Đã đo, chưa sửa · 2026-12-07 (UTC+7).
- **Cách đo** — Script `scratchpad/measure_commit.py`: tài khoản thử tạm (đã xóa), đăng nhập thật nên chạy dưới vai `authenticated` (`statement_timeout=8s`), gọi đúng `AccountIndex.upsert_document_with_chunks`; chữ lấy từ tài liệu thật, vector ngẫu nhiên 1536 chiều. Tài liệu thật trung bình ~4 đoạn/trang.
- **Kết quả** — 100 đoạn 2,1 MB 27 s lưu được; 200 đoạn 4,2 MB 37 s được; 300 đoạn 6,4 MB 99 s được; 350 đoạn 7,4 MB 137 s được; 400 đoạn 8,5 MB 124 s và 109 s được (2 lần); 500 đoạn 10,6 MB 149 s lỗi 500 (log Postgres: `canceling statement due to statement timeout`); 1000 đoạn lỗi tương tự; 2000 và 4000 đoạn (42–85 MB) đứt kết nối. Mạng lên Supabase từ máy này chỉ ~0,7–1 Mbit/s (10–12 s/MB), chiếm phần lớn thời gian. Ngưỡng: giữa 400 và 500 đoạn, tức tệp chữ dày ~100–120 trang; mỗi tệp tính riêng.
- **Phát hiện thêm** — (a) Python 3.10 `datetime.fromisoformat` không đọc mốc có 5 chữ số micro-giây Postgres trả về (`retrieval/supabase_store.py:_parse_datetime`); ~1/10 lần tải, tệp vẫn "ready" nhưng log `account_index_failed`. Sửa: bỏ `_parse_datetime`, để pydantic đọc. (b) Xóa tài khoản trong Supabase Auth lỗi `permission denied for table ns_notes` khi người dùng có Note: trigger `notestudy_private.touch_parent` (xóa dây chuyền `ns_files`/`ns_exchanges`) cập nhật `ns_notes` dưới vai `supabase_auth_admin`.
- **Đo lại với timeout thật của ứng dụng (2026-12-08)** — Script đo dùng client timeout 600 s; ứng dụng dùng `http_timeout_seconds` = 25 s cho mọi lời gọi Supabase (kể cả `ns_commit_index`, `AccountStore.request` không đặt timeout riêng như `save_file`). Chạy lại với 25 s: 100 đoạn (2,1 MB) đã `ReadTimeout`, 200 đoạn `ReadTimeout`, 300 đoạn `ReadError` — nghĩa là giới hạn thực tế trên mạng này là timeout 25 s (phụ thuộc tốc độ tải lên ~1 Mbit/s), chặt hơn nhiều so với `statement_timeout` 8 s đã đo. Tệp 121 đoạn của người dùng từng lập chỉ mục được, nên ngưỡng dao động theo tốc độ mạng lúc đó. Hướng sửa rẻ nhất: đặt timeout riêng (≥ 120 s) cho `ns_commit_index`; hướng đúng: chia lô + bỏ `tokens`.
- **Bước tiếp theo** — Chờ người dùng chọn sửa: chia lần lưu chỉ mục thành nhiều lô (và bớt dữ liệu gửi: `tokens` trùng `term_freqs`), (a), (b).

### P-20261207-05 — Xóa chế độ cục bộ (bản cũ không đăng nhập)

- **Trạng thái** — Xong, chưa commit · 2026-12-07 (UTC+7).
- **Quyết định của người dùng (2026-12-07)** — Xóa chế độ cục bộ (`NOTESTUDY_LOCAL_MODE`). Giữ nguyên `.notestudy/notes.sqlite3` (3 note, 4 tệp, 13 lượt hỏi đáp cũ) và các bảng cũ trên Supabase; ứng dụng không đọc chúng nữa.
- **Kế hoạch** — (1) Gỡ route cục bộ trong `api/app.py` (`/ingest`, `/ask`, `/documents`, `/notes*`) và nhánh cục bộ trong `api/main.py`. (2) Xóa `api/note_store.py`, `api/note_service.py`, `sql/001`–`003`, model và setting không còn dùng; chuyển `note_tag`, `timestamp` sang mã tài khoản. (3) Chuyển `test_e2e.py`, `test_office_ingest.py` (phần notebook), `test_notes.py` sang chế độ tài khoản, không bỏ test. (4) README, SUPABASE.md, `.env.example`.
- **Đã làm** — `api/app.py` chỉ còn xử lý lỗi, chặn ghi từ trang khác, phục vụ giao diện và gắn route tài khoản (`account_router` bắt buộc). `api/main.py` luôn dùng route tài khoản. Xóa `note_store.py`, `note_service.py`; `note_tag`, `timestamp` chuyển vào `account_routes.py`. Xóa model `ChatTurn`, `AskRequest`, `IngestResponse`, `DocumentsListResponse`, `ErrorResponse`; setting `notestudy_local_mode`, `notes_db_path`, `bm25_execution_mode`; `IngestService.ingest_pdf`; `list_documents`, `adopt_legacy_documents`, `delete_note_document(s)`, nhánh BM25 bằng RPC và đường gọi bằng secret key của `SupabaseStore` (giờ là lớp nền, `_rpc` do `AccountIndex` cung cấp). `/auth/config` chỉ trả `url`, `key`. Frontend bỏ chế độ `local` (`App.tsx`, `Landing.tsx`, `auth.ts`). Xóa `sql/001`–`003`, `tests/test_supabase_contract.py`. Giữ `supabase_secret_key` trong settings vì script chẩn đoán ở `H:/NoteStudy_diag` còn đọc.
- **Test chuyển sang** — `test_e2e.py`: IngestService + GraphService thật (PDF thật, Gemini mock, Ollama client qua MockTransport), giữ mọi kiểm tra cũ trừ route HTTP. `test_notes.py`: phạm vi theo tên tệp/tệp chọn ở mức graph, giữ `NotebookChat`, `ScopedSearch`, `PDF`. `test_office_ingest.py`: DOCX/PPTX lập chỉ mục và trích "mục 2", "slide 3". `test_account_routes.py` thêm: chặn Origin khác (403, không gọi Supabase), đổi tên, xóa lịch sử, `doc_ids` ngoài note → 400.
- **Kiểm tra** — `pytest -q` 94 passed (bỏ 3 test chỉ của bản cũ); `tsc`, `npm run build` đạt; import `api.main` thật: chỉ còn route `/auth/config`, `/notes*`; `/` 200, `/notes` không token 401, `/ask` cũ 404.
- **Bước tiếp theo** — Người dùng khởi động lại backend. Chưa commit.

### P-20261207-04 — Sửa mục 1, 2, 3 của lần rà soát toàn dự án

- **Trạng thái** — Xong, chưa commit · 2026-12-07 (UTC+7).
- **Rà soát** — Báo cáo ponytail-audit: 1 bảng thuật ngữ đổi sai tên trường khác; 2 tick tất cả thì tóm tắt đọc chung tối đa 400 đoạn, tệp cuối có thể mất; 3 mỗi câu hỏi tải lại toàn bộ note cho từng câu truy vấn BM25; 4 `ns_commit_index` gửi cả tệp một lần (mục 6 cũ, chưa đo); 5 hai bản API note (chế độ cục bộ, ~600 dòng, `.env` không bật); 6 thiếu test tiếng Anh cho kiểm tra địa danh; 7 lịch sử giữ đoạn trích của tệp đã xóa.
- **Đã làm** — (1) `prompts/glossary.yaml`: bỏ "University of Science" và "UIT" trần; KHTN chỉ khớp khi đi sau tên ĐHQG-HCM (khớp được qua xuống dòng như trang bìa) hoặc dạng viết tắt rõ. (2) `read_overview`: không có `doc_ids` thì lấy `state["documents"]` để đọc riêng từng tệp. (3) `AccountIndex.list_filtered_bm25_chunks` nhớ từng trang theo (filters, limit, offset) bằng task dùng chung, nên các câu truy vấn chạy song song chỉ đọc note một lần. Test: các trường nước ngoài giữ nguyên tên; test nhiều tệp thêm trường hợp `ticked=None` (hỏng trên mã cũ); `test_one_question_reads_the_note_once_for_all_its_search_queries` (hỏng trên mã cũ).
- **Kiểm tra** — `pytest -q` 97 passed. Chạy thật Ollama, không gửi `doc_ids`: đọc 2 tệp (86 đoạn, 8 lô), 46 s, trang 1 ghi "Trường Đại học Khoa học Tự nhiên, Đại học Quốc gia Thành phố Hồ Chí Minh (ĐHQG-HCM)".
- **Bước tiếp theo** — Người dùng khởi động lại backend. Còn treo: mục 4 (đo tệp lớn), 5 (quyết định bỏ chế độ cục bộ), 6, 7.

### P-20261207-03 — Tóm tắt note nhiều tệp chỉ trả lời về một tệp

- **Trạng thái** — Đã sửa mã, chưa thử trên giao diện thật, chưa commit · 2026-12-07 (UTC+7).
- **Nguyên nhân** — `read_overview` đọc tối đa 96 đoạn đầu rồi xếp theo tên tệp ("Team_8…" đứng trước "ĐC_…" vì "đ" sau "t"), cắt ở 8 lô nên tệp đầu chiếm gần hết ngân sách và tệp lớn bị cắt mất phần cuối. Bước gộp ý gộp mọi tệp vào 10 ý; qwen3:4b giữ ý của tệp đầu và bỏ tệp còn lại.
- **Đã làm** (`graph/builder.py`) — Đọc từng tệp đã chọn riêng (tối đa 400 đoạn mỗi tệp). Chia 8 lô cho các tệp theo kiểu tệp nhỏ lấy đủ, tệp lớn chia phần còn lại; tệp vượt phần của mình thì lấy đoạn rải đều từ đầu tới cuối; một lô không trộn hai tệp. Gộp ý theo từng tệp (mỗi tệp tối đa `max(3, 10 // số tệp)` ý). Test `test_overview_of_several_files_reads_and_merges_each_file`.
- **Kiểm tra** — `pytest -q` 86 passed; test mới hỏng trên mã cũ.
- **Thử thật lần 1** — Graph thật, Ollama `qwen3:4b`, dump note `4bffa972…` (`scratchpad/calculus.json`, 111 đoạn), tick 2 tệp: nguồn có cả hai tệp (trước khi sửa chỉ Team_8), nhưng ý gộp chung, không theo từng tệp.
- **Lượt 2: trả lời theo từng tệp như mẫu của người dùng** — (1) `ClaimCitation.document` (nhãn phần tệp, server đặt theo `doc_id` của đoạn đầu tiên); `verify_claims_and_build_citations(document_labels=…)` dựng markdown `## 1. <tệp>` / `### <chủ đề>` / gạch đầu dòng. (2) Bước gộp đổi sang `OverviewOutline`: mô hình chỉ trả `title` và các nhóm `{heading, idea_ids}`, không viết lại ý (trước đó qwen3:4b viết lại 32 ý thì vượt `num_predict`, tệp kia trả sai id → cả hai rơi về ý thô). Mỗi tệp được gộp riêng, kể cả tệp chỉ có 1 lô. Lỗi gộp thì giữ tối đa 16 ý rải đều. (3) Mỗi lô chỉ góp `max(3, ceil(16 / số lô của tệp))` ý (`<max_ideas>` trong prompt và cắt ở server) để ý trải đều cả tệp. (4) Prompt `rag_answer` (lô overview) giữ số, tên riêng, địa danh; `overview_reduce.md` viết lại. (5) Frontend `AnswerContent.tsx`: nhóm theo `document` (tiêu đề đánh số) rồi theo chủ đề, luôn dùng gạch đầu dòng; CSS `.answer-document`. Log `reduce_overview` ghi lý do lỗi.
- **Kiểm tra lượt 2** — `pytest -q` 86 passed; `tsc`, `npm run build` đạt. Chạy thật 58 giây: "1. Báo cáo giữa kỳ: Dự án WorkspaceAI (Team_8…)" 13 ý, trang 1–16, 5 chủ đề; "2. Đề cương môn học Vi tích phân 2B (ĐC_CLC…)" 16 ý, trang 1–9 (tín chỉ, 4 chương, tài liệu, vắng 20%, gian lận 0 điểm). Backend đã khởi động lại với mã mới.
- **Còn lại** — qwen3:4b có lúc dịch "VIETNAM NATIONAL UNIVERSITY HO CHI MINH CITY" thành "ĐHQG Hà Nội" (2/3 lần chạy; đoạn văn đúng). Thiếu tỉ lệ đánh giá 10/20/30/40% và danh sách sinh viên. Hai ý trùng kiểu "Đề cương … ĐHQG-HCM".
- **Lượt 3: chặn đổi địa danh khi dịch** — (1) Prompt `rag_answer.md`, `overview_reduce.md`: không dịch tên tổ chức, trường, khoa, công ty, địa danh; chép nguyên văn theo đoạn. (2) `graph/citations.py` `_unsupported_place`: ý (cả heading) nhắc Hà Nội / Hồ Chí Minh (HCM, HCMC, Sài Gòn…) / Đà Nẵng / Hải Phòng / Cần Thơ mà đoạn được trích không có địa danh đó (so theo từ, bỏ dấu, mọi cách viết) thì bị loại, log `claim_rejected reason=place_not_in_cited_chunks`. Áp dụng cho mọi câu trả lời. Test `tests/test_citations.py` (7 trường hợp). `pytest -q` 93 passed.
- **Kiểm tra lượt 3** — 2 lần chạy thật (44 s, 39 s): cả hai lần mô hình vẫn viết "ĐHQG Hà Nội" (cách 1 không đủ với qwen3:4b), server loại đúng ý đó (1 ý mỗi lần); không còn "Hà Nội" trong câu trả lời; ĐC_CLC ghi đúng "ĐHQG-HCM". Mất mát: ý giới thiệu trang 1 của Team_8 (trường, danh sách sinh viên) bị bỏ cùng chỗ sai. Backend đã khởi động lại.
- **Lượt 4: bảng thuật ngữ** — `prompts/glossary.yaml` (tên tiếng Anh → tên tiếng Việt chính thức: ĐHQG-HCM, ĐHQG-HN, KHTN, Bách khoa, UIT, Khoa CNTT, các thành phố; người dùng tự thêm được) và `graph/glossary.py` `vietnamese_names()`: khớp không phân biệt hoa thường/khoảng trắng, nguyên từ, tên dài nhất thắng. `_format_pdf_context_xml(..., use_vietnamese_names=language == "vi")` thay tên tiếng Anh bằng tên tiếng Việt trong đoạn gửi mô hình; đoạn lưu trữ và đoạn trích cho người dùng giữ nguyên. Bản đầu chèn ghi chú "[tên tiếng Việt: …]" thì mô hình viết lại ghi chú thành ý ("…có tên tiếng Việt là…"), nên đổi sang thay thẳng. Lớp kiểm tra địa danh của lượt 3 giữ làm chốt chặn. `pytest -q` 95 passed.
- **Kiểm tra lượt 4** — 2 lần chạy thật (42 s, 38 s): cả hai lần ý trang 1 ghi đúng "Đại học Quốc gia Thành phố Hồ Chí Minh (ĐHQG-HCM) … Trường Đại học Khoa học Tự nhiên và Khoa Công nghệ Thông tin", không ý nào bị loại vì địa danh. Backend đã khởi động lại.
- **Bước tiếp theo** — Người dùng thử trên giao diện. Chưa commit.

### P-20261207-02 — Ollama tóm tắt trả "không đủ thông tin"

- **Trạng thái** — Đã sửa mã, chờ khởi động lại backend · 2026-12-07 (UTC+7).
- **Đã làm** — Lượt 15:07–15:08 (exchange 58, 59, note `4bffa972…`, tệp MTH00006 38 đoạn, `ready`) trả `insufficient_context` sau khoảng 9 giây. Cùng câu đó, Gemini (exchange 57) trả lời đúng. Lúc kiểm tra, Ollama không chạy ở 11434. `generate_grounded_answer` nuốt lỗi từng lô overview nên khi mọi lô đều lỗi thì hiện "không đủ thông tin". Đã sửa: khi không lô nào trả lời được, ném lại lỗi cuối (`graph/builder.py`). Thêm test `test_overview_reports_the_error_when_every_batch_fails`.
- **Kiểm tra** — `pytest -q` 85 passed. Bật `H:\Ollama\ollama.exe serve` rồi chạy graph thật trên dump của note: 4 lô, 10 ý, 9 nguồn, 44 giây, trạng thái ok.
- **Bước tiếp theo** — Người dùng khởi động lại `python -m api.main` (PID cũ 4128 vẫn chạy mã cũ) và giữ Ollama chạy khi chọn Ollama.
- **Quyết định (2026-12-07)** — Giữ Ollama `qwen3:4b`, không kéo `qwen3:8b`, không đặt `OLLAMA_ROUTER_MODEL`. Mục "Còn chờ (2)" của P-20261206-01 đóng lại. Lỗi bỏ sót ý phải sửa bằng truy xuất, prompt hoặc chia đoạn.

### P-20261206-09 — Chuyển tiếp và biểu tượng chờ trên frontend

- **Trạng thái** — Hoàn tất · 2026-12-06 (UTC+7).
- **Đã làm** — Thêm vòng xoay dùng chung cho sổ tay, tài liệu, hỏi đáp và xác thực. Thêm phản hồi khi nhấn và chuyển tiếp khi mở nội dung. Đưa trạng thái chờ câu trả lời vào hội thoại để giữ chiều cao ô soạn, có hỗ trợ tùy chọn giảm chuyển động.
- **Kiểm tra** — TypeScript và Vite build đạt. Edge ở 1440 px và 390 px với API mô phỏng có độ trễ kiểm tra được tải phiên, mở và tạo sổ tay, tải và lập chỉ mục tệp, hỏi đáp thành công và báo lỗi có giữ bản nháp, mở trích dẫn, đóng thư viện bằng Escape, xóa lịch sử và lỗi đăng nhập email. Ô soạn giữ nguyên kích thước và vị trí khi đang chờ. Vòng xoay hiển thị tĩnh với tùy chọn giảm chuyển động.
- **Bước tiếp theo** — Đã bàn giao thay đổi frontend.

### P-20261206-07 — Sửa các lỗi chất lượng từ bộ đánh giá

- **Trạng thái và cập nhật lần cuối** — Xong · 2026-12-06 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Người dùng giao tự lên kế hoạch, sửa theo thứ tự đề xuất, tránh xung đột giữa các lần sửa. Thứ tự: (a) chờ đo bge xong (không sửa `prompts/` khi đang đo vì prompt đọc lại mỗi lần gọi) → kết luận bge; (b) lỗi 5 (khẳng định không có căn cứ, S15 Ollama); (c) lỗi 2 (câu hỏi Việt không tìm đoạn Anh, W04); (d) lỗi 3 (trả lời sai ngôn ngữ, W10); (e) lỗi 4 (bỏ sót ý: W08, W13, S10, S14); (f) lỗi 6 (tóm tắt Ollama quá 240 s, W17); (g) đo lại cả bộ, so với `baseline`; (h) commit (không push).
- **Quy tắc tránh xung đột** — Mỗi lần chỉ sửa một lỗi; đo câu liên quan + câu đã đạt cùng loại trước khi sang lỗi sau; không chạy hai lần đo cùng lúc khi một lần đang dùng để so sánh.
- **Đã làm**
  - (a) bge cả bộ (`H:/NoteStudy_diag/eval_bge_rescored.jsonl`): Gemini 64/70 (= baseline; W08 +, S10 −), Ollama 47/69 (baseline 52; S05, W16, W05 −), chậm hơn 0,6–1,5 s, W04 vẫn trượt → KHÔNG bật bge.
  - (b) Lỗi 5: `prompts/rag_answer.md` quy tắc 8 mới "Silence is not evidence" + ví dụ mã hóa đầu cuối (bản không có ví dụ: Ollama vẫn bịa 2/2). Đo `eval_fix5c.jsonl` (10 câu × 2 lượt): Gemini 20/20; Ollama 16/20, S15 + W16 từ chối đúng 4/4; W05, W13 trượt vì bỏ sót ý/ngôn ngữ như baseline (lỗi 3, 4).
  - (c) chuẩn bị: `RouteDecision.english_query`, state `extra_queries` (câu con + bản tiếng Anh, mỗi truy vấn tìm riêng); test cập nhật; `pytest -q` 70 passed. Nguyên nhân W04: đoạn p14:c8 (DRAFT, APPROVED…) không vào top 12 với câu hỏi Việt, hạng 5 với câu Anh.
  - Phát hiện mới (lỗi 7): bộ chia đoạn coi văn bản căn đều (nhiều khoảng trắng) là bảng → chèn " | " giữa các từ (nhiều đoạn WorkspaceAI). Cần sửa `_COLUMNS`/`_is_table_row` và tải lại tài liệu.
  - (c) Lỗi 2: `prompts/router.md` thêm `english_query`. Router Ollama tạo bản Anh đúng. Thứ hạng: W04 đoạn p14:c8 từ ngoài top 12 → hạng 7 (trong top 8); S05 đoạn bước truyền tệp hạng 4 → 2. Ollama vẫn trượt W04 (chọn trạng thái kết quả gửi ở trang 19, câu hỏi có hai cách hiểu) và S05 (đủ 5 bước nhưng không ghi tên frame — lỗi 4). Gemini chưa đo được: hết hạn mức ngày của Google (429 daily) trong `eval_fix2.jsonl`.
  - (d) Lỗi 3: `generate_grounded_answer` nhắc ngôn ngữ sau câu hỏi (W13 hết trả lời tiếng Anh); `route_query` ép `vi` khi câu hỏi có dấu tiếng Việt và không xin tiếng Anh (`_written_in_vietnamese`, W10 do router chọn `en` vì "Shatz (2026)"); test 4 trường hợp; `pytest -q` 74 passed. Đo Ollama `eval_fix3b.jsonl`: W10 2/2, W15/S17 tiếng Anh 4/4, S18 2/2.
- **Vướng mắc (đã qua)** — Hạn mức ngày Gemini hết lúc ~14:40 do các lần đo, làm mới lúc 15:00.
  - (e) Lỗi 4: `prompts/rag_answer.md` quy tắc 7 "Answer every part… copy numbers exactly…". Đo Ollama `eval_fix4.jsonl`: S14 đạt (giữ 3,07); S05, S10, W08, W13 vẫn thiếu ý — giới hạn model 4B; câu đã đạt không tụt.
  - (f) Lỗi 6: nguyên nhân Ollama không giới hạn `num_predict` (một lần gọi lặp chữ >240 s; lần thường mỗi gọi ≤14 s, cả câu ~80 s). `ollama_client.py` `num_predict=3072` cho lời gọi JSON; `generate_grounded_answer` bỏ qua lô tóm tắt lỗi thay vì hỏng cả câu. Test `test_ollama_structured_calls_cap_output_length`, `test_overview_keeps_other_batches_when_one_batch_fails` (thất bại khi bỏ sửa); `pytest -q` 76 passed. Đo W17, S16 × 3: 6/6, trung vị 78 s (S16 baseline ~40 s — câu trả lời dài hơn do quy tắc 7).
  - (g) Đo cả bộ lần 1 (`eval_after_rescored.jsonl`, cùng mẫu chấm với `eval_baseline_rescored.jsonl`): Gemini 66/70 (baseline 64), Ollama 55/70 (baseline 52) nhưng có câu tụt. Mở rộng mẫu W02, W05 (câu trả lời đúng diễn đạt khác).
  - Gỡ tụt: (1) lời nhắc ngôn ngữ cuối prompt làm Ollama bịa S15 và tóm tắt lệch W17 — thử bỏ: S15 3/3, W17 3/3 → đã gỡ; lỗi 3 chỉ còn sửa ở router (`_written_in_vietnamese`). (2) Quy tắc 7 chỉ áp dụng ngoài tóm tắt. (3) `english_query` đẩy p7:c4, p6:c3 khỏi top 8 của S10 (tài liệu Việt) → chỉ gộp kết quả truy vấn tiếng Anh khi đa số đoạn tìm được bằng câu gốc không phải tiếng Việt (`_is_vietnamese_text` trong `fuse_candidates`); test `test_english_query_is_fused_only_for_english_material` (thất bại khi bỏ điều kiện); `pytest -q` 78 passed. Gemini S10 2/2 lại đạt; W04 còn trượt — Gemini dịch "statuses" không khớp "states", đoạn p14:c8 nhiễu " | " (lỗi 7).
- **Kết quả cuối** (so cùng lượt với `eval_baseline_rescored.jsonl`):
  - Ollama 2 lượt (`H:/NoteStudy_diag/eval_final.jsonl`): 63/70 (baseline 52), ý 90% (82%); không câu nào tụt. Đạt thêm: S10, S14, S15, S17, W05, W10, W17. Còn trượt: W04 (lỗi 7), W08, W13 (bỏ sót ý, W13 lẫn tiếng Anh), S10 lượt 2.
  - Gemini 1 lượt (`eval_final_gemini.jsonl`): 33/35 (baseline cùng lượt 32). Đạt thêm S15, W08. Tụt S12 (đo lại 0/2): đoạn p10:c0 vẫn hạng 7 trong ngữ cảnh nhưng Gemini chọn kể vấn đề đồng bộ trang 5 — chưa sửa. W04 còn trượt.
- **Trạng thái** — Xong (a)–(g); (h) commit.
- **Còn lại** — Lỗi 7 (nhiễu " | " khi chia đoạn văn bản căn đều; cần sửa chunker + tải lại tài liệu) — có thể giúp W04, W13; S12 Gemini; bỏ sót ý của model 4B (W08, W13, S05 tên frame); Ollama tóm tắt ~80 s.

### P-20261206-06 — Đưa NoteStudy lên GitHub

- **Trạng thái và cập nhật lần cuối** — Xong · 2026-12-06 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Đẩy mã nguồn hiện tại lên `Pgkhiem31/NoteStudy`, đối chiếu commit trên GitHub với commit cục bộ.
- **Đã làm** — Khởi tạo Git cục bộ với nhánh `main`, cấu hình `origin` và đẩy commit đầu tiên `593c764`. Giữ `.env`, dữ liệu ứng dụng và tệp công cụ cục bộ ngoài repo.
- **Kiểm tra** — Commit dự án trên `origin/main` khớp với `HEAD` sau khi đẩy. `npm run build` đạt, `pytest -q` đạt 64 bài. `git diff --cached --check` báo bốn dòng trống cuối tệp đã có sẵn trong mã nguồn.

### P-20261206-06 — Bộ câu hỏi đánh giá chất lượng hỏi đáp

- **Trạng thái và cập nhật lần cuối** — Xong · 2026-12-06 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Soạn bộ câu hỏi kiểm thử cho `Report Socket .pdf` và `WorkspaceAI_Report_Template_Cover.pdf`: mỗi câu có ý bắt buộc (regex), trang nguồn, kỳ vọng route/overview/từ chối; mọi ý bắt buộc phải khớp văn bản tài liệu. Người dùng duyệt trước khi dùng để đo.
- **Đã làm** — Xuất văn bản hai tài liệu từ Supabase: `H:/NoteStudy_diag/chunks.txt`, `chunks_workspace.txt` (`dump_chunks.py <out> [note_id]`). Viết `evals/questions.yaml`: 35 câu (S01–S18 Report Socket, W01–W17 WorkspaceAI), 104 ý bắt buộc; loại: fact 17, procedure 2, why 3, multi 4, follow_up 2, abstain 2, summary 2, english 2, direct 1. Không đưa tên thành viên nhóm vào câu hỏi.
- **Kiểm tra** — `H:/NoteStudy_diag/check_questions.py`: mọi ý khớp văn bản tài liệu và đúng trang ghi trong `pages`; `must_not` không xuất hiện trong tài liệu; 0 lỗi.
- **Duyệt** — Người dùng đã duyệt bộ câu hỏi (2026-12-06).
- **Bộ chạy** — `evals/run_eval.py` (`python -m evals.run_eval --dump <note.json>... --provider ollama --provider gemini --runs 2 --out <jsonl> --label X [--only S01,W03]`): graph thật trên dump chunk (BM25 python như AccountIndex), chấm route, mode, ngôn ngữ, ý bắt buộc, bịa đặt, từ chối, trang trích dẫn. Test `tests/test_eval_scoring.py`; `pytest -q` 68 passed. Chạy thử 3 câu Gemini: 2/3 đạt (W08 thiếu "dùng một lần", lỗi thật).
- **Mốc `baseline`** (chỉ mục hiện tại adaptive-v1, top 8, NoOp reranker; `H:/NoteStudy_diag/eval_baseline_rescored.jsonl`): Gemini 64/70 lượt đạt, ý 92%; Ollama 52/69, ý 81%, 1 lỗi hết thời gian (W17 tóm tắt 155 đoạn, 268 s). Đã nới mẫu cho 4 câu trả lời đúng bị chấm sai (W03, W05 "vô hiệu", S15 must_not "không được mã hóa"), chấm lại bằng `H:/NoteStudy_diag/rescore.py`.
- **Lỗi thật xếp theo mức độ** — (1) Router đưa câu hỏi về tài liệu sang `direct` rồi bịa: S15 Gemini (AES/TLS), S17 Ollama (câu tiếng Anh). (2) Không tìm được đoạn tiếng Anh từ câu hỏi tiếng Việt: W04 trạng thái email (cả hai model). (3) Ollama trả lời tiếng Anh cho câu hỏi tiếng Việt khi nguồn tiếng Anh (W10). (4) Bỏ sót ý dù có ngữ cảnh: W08, W13, S10, S14. (5) S15 Ollama khẳng định điều tài liệu không nói. (6) Tóm tắt tài liệu lớn bằng Ollama có lúc quá 240 s.
- **Sửa lỗi (1)** — `graph/builder.py` `route_query`: `<scope_selected>` là true khi note có tài liệu (`state["documents"]`), không chỉ khi lọc một file; test `test_router_treats_notebook_documents_as_selected_scope`; `pytest -q` 70 passed. Đo S15, S17, S18, W16 × 3 lượt (`H:/NoteStudy_diag/eval_fix1.jsonl`): Gemini 12/12 (S15 từ chối đúng, không còn AES/TLS); Ollama 9/12 — S17 tra tài liệu, trả 5000 và 64 KiB; S18 vẫn `direct`. Còn S15 Ollama: route đúng `pdf` nhưng khẳng định "không được mã hóa đầu cuối" (lỗi 5, bước kiểm chứng).
- **Đang chạy** — Đo cả bộ với bge (`H:/NoteStudy_diag/eval_bge.jsonl`), bắt đầu trước khi sửa lỗi (1) nên so với `baseline`.
- **Bước tiếp theo** — Đo lại cả bộ sau sửa lỗi (1) để chắc không câu nào tệ đi; chọn lỗi tiếp theo.

### P-20261206-05 — Reranker cục bộ bge-reranker-v2-m3

- **Trạng thái và cập nhật lần cuối** — Xong, chưa bật mặc định · 2026-12-06 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Cài torch (CUDA, RTX 5060 8 GB) + sentence-transformers, thêm `LocalReranker` (BAAI/bge-reranker-v2-m3) chọn bằng cấu hình, đo lại câu hỏi P2P/LAN bằng `run_diag.py` so với RRF hiện tại; `pytest -q` đạt.
- **Đã làm** — `.venv`: torch 2.11.0+cu128 (GPU chạy), sentence-transformers 6.3.0. `retrieval/reranker.py` `LocalReranker` (CrossEncoder, max_length 1024, chạy trong thread, khóa 1 batch); `config/settings.py` `local_rerank_model`; `api/main.py` thứ tự Cohere → local → NoOp; `.env.example`, README; test `test_local_reranker_orders_by_cross_encoder_score`. `run_diag.py` dùng `LOCAL_RERANK_MODEL` và ghi `rerank_order`, `rerank_seconds`.
- **Kiểm tra** — `pytest -q` 64 passed. Đo câu P2P/LAN, top 8 (`runs_cmp.jsonl`), rerank 0,4–0,6 s/câu, VRAM tổng ~5 GB cùng qwen3:4b:
  - Ollama + chỉ mục hiện tại: RRF nêu 10 giây 2/3, online/away 3/3, HELLO 2/3; bge 0/3 cả ba (đoạn có trong ngữ cảnh, model không nêu; 4 ý, lặp WASSUP).
  - Ollama + chỉ mục v2: RRF HELLO 0/3; bge HELLO 3/3, còn lại như nhau.
  - Gemini: bge thêm online/away 2/2 trên chỉ mục hiện tại; v2 như nhau.
  - RLock và ba luồng UDP: 0 ở mọi cấu hình; p5:c3 không vào ứng viên, p5:c2 lên hạng 12 (trước 17). bge xếp đoạn mục lục p2:c3 hạng 3 (bộ lọc tiêu đề vẫn loại).
- **Bước tiếp theo** — Chưa bật mặc định vì kết quả lẫn lộn; nếu bật thì sau khi tải lại PDF (chỉ mục v2). Cần đo thêm câu hỏi khác.

### P-20261206-04 — Sửa 18 mục của báo cáo rà soát

- **Trạng thái và cập nhật lần cuối** — Xong (trừ mục 2, 13, 14) · 2026-12-06 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Sửa tuần tự mục 1 → 18 trong báo cáo P-20261206-03; sau mỗi mục `pytest -q` phải đạt; mục ảnh hưởng chất lượng trả lời đo lại bằng `run_diag.py` (thư mục diag của P-20261206-02; `chunks_v2.json` = PDF chia lại bằng mã mới).
- **Workspace và tệp liên quan** — Xem danh sách tệp ở P-20261206-03.
- **Đã làm**
  - Mục 1: `ingest/adaptive_chunker.py` gom tiêu đề liền nhau (cờ `has_body`), thêm `is_heading_only`; `select_context` bỏ chunk chỉ có tiêu đề; phiên bản chia đoạn `adaptive-v2`. Test mục lục + test lọc trong `test_routing`. Đo: 53 → 30 chunk; chỉ mục cũ + lọc + top 8: ý 10 giây 3/3 (trước 0/3).
  - Mục 2: bị chặn — công cụ không cho sửa `.env`. Người dùng cần đổi `RERANK_TOP_N=5` thành `8` (hoặc xóa dòng).
  - Mục 3: tìm kiếm bằng cả câu viết lại và câu gốc (`search_queries` trong `graph/builder.py`); RRF nhận nhiều danh sách (`retrieval/fusion.py`, `retrieval/interfaces.py`, bỏ `query_embedding` khỏi state). Đo "UDP có vai trò gì" + lịch sử: p6c2 trở lại ngữ cảnh 2/2.
  - Mục 4: `retrieval/ollama_client.py` dùng `model.startswith("qwen3")`; test trong `test_gemini_clients.py`. Đo qwen3.5:4b: 57–66 s → 4–9 s.
  - Mục 5: `api/app.py` `generate_answer` trả `AskResponse.model_validate({**res, ...})`; test overview trong `test_notes.py`.
  - Mục 6: `config/logging.py` thêm `request_id` (ContextVar) vào mọi dòng log; `GraphService.run` đặt mã và trả `request_id`; `AskResponse.request_id`.
  - Mục 7: `NoteService.ask_locks` cho hỏi đáp và xóa lịch sử; `delete` giữ cả hai khóa; test hỏi trong lúc lập chỉ mục.
  - Mục 8: `_format_history_xml` cắt câu trả lời cũ còn 1.500 ký tự (`_HISTORY_ANSWER_CHARS`).
  - Mục 9: `RouteDecision.sub_questions` (tối đa 3, chỉ ở search), `prompts/router.md`, `search_queries` tìm từng câu con. Đo top 8: ý 10 giây Ollama 5/6, Gemini 2/2.
  - Mục 10: `api/main.py` dùng `CohereReranker` khi có `COHERE_API_KEY` (hiện chưa có → NoOp); `.env.example`, README; test MockTransport.
  - Mục 11: Gemini `temperature: 0` cho JSON; đo 4/4/4 ý, 10 giây 3/3.
  - Mục 12: xóa `ExactBM25Retriever` khỏi `retrieval/bm25.py` và `retrieval/__init__.py`.
  - Mục 13: BỎ QUA. Đoạn RLock p5c3 kề p5c2 (hạng 17, ngoài top 8) nên mở rộng đoạn kề không kéo vào; lấy đoạn kề từ DB cần RPC + migration Supabase → chờ người dùng quyết.
  - Mục 14: BỎ QUA. OCR cần chọn công cụ (Tesseract/Gemini vision). PDF thử có 8 ảnh; ảnh trang 6 chứa định dạng HELLO.
  - Mục 15: `NoteWorkspace.tsx` hỏi trạng thái tải lên mỗi 3 s (trước 1,2 s); `npm run build` đạt.
  - Mục 16: `account_routes.py` nhịp tim 300 s cập nhật `ns_files` trong lúc lập chỉ mục (trigger `ns_touch_file` đặt `updated_at`); test.
  - Mục 17: README mô tả tìm nhiều truy vấn, bỏ đoạn tiêu đề, `RERANK_TOP_N` mặc định 8.
  - Mục 18: xóa 6 dòng DEBUG-TEMP trong `graph/builder.py`.
- **Kiểm tra** — `pytest -q` 63 passed. Đo cuối (top 8, 2 lượt mỗi provider): Ollama 6 ý, trích dẫn 10 giây/online-away/HELLO 2/2; Gemini 4 ý, 10 giây 2/2 trong câu trả lời.
- **Trạng thái** — Xong, trừ mục 2 (người dùng sửa `.env`), 13, 14.
- **Bước tiếp theo** — Người dùng đặt `RERANK_TOP_N=8` trong `.env`; tải lại PDF cũ để có chunking adaptive-v2; quyết định mục 13/14.

### P-20261206-03 — Rà soát toàn bộ luồng xử lý (ponytail-audit)

- **Trạng thái và cập nhật lần cuối** — Chờ · 2026-12-06 (UTC+7). Báo cáo đã gửi; chờ người dùng chọn mục cần sửa.
- **Yêu cầu và tiêu chí bàn giao** — Quét các luồng ingest, truy xuất, graph hỏi đáp, API tài khoản/cục bộ, frontend; báo cáo những gì cần sửa và phát triển, xếp theo mức độ. Chỉ báo cáo, không sửa mã.
- **Workspace và tệp liên quan** — `ingest/adaptive_chunker.py:107-112`, `graph/builder.py` (rewrite_query, select_context, _format_history_xml), `api/app.py:243-255`, `api/note_service.py:71-91`, `retrieval/ollama_client.py:49`, `retrieval/gemini_clients.py:125`, `config/logging.py`, `api/main.py:28`, `retrieval/bm25.py:71-122`, `api/account_routes.py:144-155`.
- **Đã làm** — Báo cáo 18 mục (3 phải sửa, 8 nên sửa, 7 nên có). Kiểm chứng thêm: câu "UDP có vai trò gì" nay đi route pdf 6/6 (lỗi route direct cũ đã hết); có lịch sử thì rewrite thêm "trong hệ thống Peer-to-Peer" 3/3 và mất chunk p6c2; 2/5 chỗ ngữ cảnh là chunk mục lục.
- **Đang làm dở** — Không có.
- **Kiểm tra** — Replay bằng `run_diag.py` (thư mục diag của P-20261206-02); `pytest -q` 55 passed.
- **Vướng mắc** — Chờ người dùng chọn mục (đánh số trong báo cáo).
- **Bước tiếp theo** — Sửa theo số người dùng chọn; mỗi mục kèm test và đo lại bằng `run_diag.py`.

### P-20261206-02 — Chẩn đoán thiếu ý trong câu trả lời (Report Socket)

- **Trạng thái và cập nhật lần cuối** — Chờ · 2026-12-06 (UTC+7). Chẩn đoán xong; chờ người dùng duyệt đề xuất.
- **Yêu cầu và tiêu chí bàn giao** — Chẩn đoán vì sao câu "Kiến trúc Peer-to-Peer và cơ chế phát hiện thiết bị qua mạng LAN hoạt động thế nào?" thiếu ý (10 giây, online/away, gói HELLO, RLock/3 luồng UDP). Kiểm chứng H1–H7 bằng log/dữ liệu; log tạm đánh dấu `# DEBUG-TEMP`; không sửa logic nghiệp vụ, không đọc `.env`; chỉ đề xuất sửa. Báo cáo 7 phần theo yêu cầu.
- **Workspace và tệp liên quan** — `H:/NoteStudy`; `graph/builder.py`, `graph/state.py`, `prompts/router.md`, `prompts/rag_answer.md`, `retrieval/`, `ingest/adaptive_chunker.py`, `config/settings.py`.
- **Đã làm**
  - Đọc mã. Cấu hình hiệu lực (chỉ tham số không bí mật): `rerank_top_n=5` (`.env` ghi đè mặc định 8), `keyword_top_k=20`, `vector_top_k=20`, `rrf_max_results=20`, threshold None, `chunk_size=800/overlap=120`, chế độ tài khoản (`AccountIndex` ép BM25 `python`).
  - Thêm log `# DEBUG-TEMP` ở `graph/builder.py` (`select_context`, `generate_grounded_answer`).
  - Script chẩn đoán (ngoài repo): `H:/NoteStudy_diag/` (`dump_chunks.py`, `dump_exchanges.py`, `run_diag.py`) — dựng lại graph thật trên 53 chunk của tệp `Report Socket .pdf` (note `92017fc2-…`).
  - Phát hiện: log `keyword_results=10, claims=3, sources=2` và dãy RRF `0.0325…0.0156` là của câu "UUID là gì?" (exchange #13), không phải câu test. Câu test: keyword=20, top 5 = p3c1, p3c2, p4c2, p7c2, p2c3 (chunk mục lục); ý 10 giây ở p7c3 hạng 9, p6c2 hạng 11, p5c2 hạng 17; RLock (p5c3) ngoài 20 ứng viên. Trang 2 (mục lục) bị chia thành 20 chunk tiêu đề.
  - Thử nghiệm (21 lượt, kết quả `runs.jsonl` trong thư mục diag): ý 10 giây xuất hiện 0/5 ollama top5, 0/3 gemini top5, 0/3 ollama top8, 3/3 ollama top10, 0/3 ollama top5 có lịch sử, 0/3 qwen3.5:4b top5. Ollama temperature 0 → 5/5 lượt giống hệt, khớp exchange #12. Bigram BM25 làm chunk mục lục lên cao hơn. Tách riêng câu "phát hiện thiết bị" đưa p7c3 lên hạng 6.
  - Báo cáo 7 phần đã gửi người dùng. Chưa sửa logic nghiệp vụ.
- **Đang làm dở** — Không có.
- **Kiểm tra** — Replay khớp chính xác điểm RRF trong log (câu UUID) và câu trả lời exchange #12; `.venv/Scripts/python -m pytest -q` → 55 passed (sau khi thêm DEBUG-TEMP).
- **Vướng mắc** — Chờ người dùng chọn đề xuất sửa. Log DEBUG-TEMP còn ở `graph/builder.py:334-338, 420`.
- **Bước tiếp theo** — Người dùng duyệt đề xuất; áp dụng từng đề xuất, chạy lại `run_diag.py` (3 lượt/cấu hình) để đo; xóa DEBUG-TEMP.

### P-20261206-01 — Sửa định tuyến và luồng tóm tắt

- **Trạng thái và cập nhật lần cuối** — Chờ · 2026-12-06 (UTC+7). Prompt 0–6 đã làm; chờ người dùng quyết định các mục trong Vướng mắc.
- **Yêu cầu và tiêu chí bàn giao** — Thực hiện lần lượt prompt 0 → 6 trong `FIX_PROMPTS.md`; sau mỗi prompt `pytest -q` phải đạt. Không sửa `.env` thật, không tải mô hình Ollama.
- **Workspace và tệp liên quan** — `H:/NoteStudy`; `graph/builder.py`, `prompts/router.md`, `prompts/rag_answer.md`, `config/settings.py`, `.env.example`, `README.md`, `tests/test_routing.py`.
- **Đã làm**
  - Prompt 0 (đo hiện trạng, không sửa mã). Kết luận:
    - Xác nhận: `graph/builder.py:132` nhận `RouteDecision` từ LLM và dùng nguyên `retrieval_mode`, không có lớp kiểm tra (chỉ có lối tắt regex fullmatch ở `builder.py:45-63`).
    - Xác nhận: luồng overview gọi LLM theo từng lô (`builder.py:341`), chỉ lọc câu trùng y hệt sau casefold (`builder.py:340,358`), không có bước gộp.
    - Xác nhận: quy tắc 8 `prompts/rag_answer.md:13` chỉ nói "Do not introduce a conclusion about material outside this batch", không cấm rõ câu "tài liệu không mô tả X", không nói trả rỗng khi lô không liên quan.
    - Xác nhận một phần: `RERANK_TOP_N` mặc định 5 (`config/settings.py:54`, kèm `le=5`). Reranker không phụ thuộc khóa Cohere: `api/main.py:30` luôn dùng `NoOpReranker`.
    - `num_ctx` không được đặt ở đâu trong mã (`retrieval/ollama_client.py` không gửi `options.num_ctx`), nên dùng mặc định của máy chủ Ollama.
  - Prompt 1: `graph/builder.py` thêm `_asks_overview` (bỏ dấu, tìm dấu hiệu tóm tắt/tổng quan/ý chính/chủ đề chính/dàn ý/đề cương/nội dung chính/summary/overview/outline/main ideas/main topics/key points). LLM trả overview mà câu không có dấu hiệu → ép về `search`, reason thêm `overview_overridden`, log `extra.overview_overridden`. `prompts/router.md`: câu nêu chủ đề cụ thể luôn `search`, thêm 2 phản ví dụ. Test `test_llm_overview_mode_requires_summary_cue` (5 trường hợp).
  - Prompt 2: viết lại quy tắc 8 `prompts/rag_answer.md`: lô chỉ là một phần tài liệu, chỉ rút ý liên quan câu hỏi, cấm nhận xét điều tài liệu thiếu/không mô tả, lô không liên quan trả `insufficient_context: true`, `claims: []` (schema `GroundedAnswerPayload` đã có). `builder.py` vốn đã bỏ lô `insufficient_context` (`continue`) và lô rỗng nên không sửa. Test `test_overview_skips_batches_without_claims`.
  - Prompt 3: `RERANK_TOP_N` mặc định 8 (`config/settings.py`, giới hạn nâng từ `le=5` lên `le=20`), `.env.example` và bảng README cập nhật. `.env` thật không sửa: nên đặt `RERANK_TOP_N=8`. Ngân sách context: mã không đặt `num_ctx` (Ollama dùng mặc định máy chủ, giả định 4096). 8 đoạn × 800 ký tự + thẻ XML ≈ 7.200 ký tự ≈ 2.400 token tiếng Việt, cộng prompt hệ thống ≈ 700 token và JSON đầu ra ≈ 800 token → ≈ 3.900/4.096: vừa sát giới hạn, ngang một lô overview hiện có (7.600 ký tự). Đề xuất đặt `options.num_ctx=8192` cho Ollama — chờ người dùng quyết định, chưa sửa.
  - Prompt 4: `graph/builder.py` thêm `reduce_overview_claims`: khi overview có >1 lô, gửi các ý (mã `I1..In`) cho LLM gộp bằng `prompts/overview_reduce.md` (tải qua `_answer_prompt`, giữ `answer_language`), tái dùng schema `GroundedAnswerPayload`; tối đa 10 ý; mỗi ý gộp nhận hợp các chunk_id thật của ý gốc, mã lạ bị bỏ. Lỗi `ExternalServiceError`/`ValueError` hoặc kết quả rỗng → giữ kết quả ghép cũ và log `reduce_overview` status `fallback_*`. Test: `test_overview_merges_batch_ideas_with_real_chunk_citations` (1 lô bỏ qua gộp, 3 lô gộp, nguồn đúng chunk thật); test overview cũ giả lập lỗi gộp để kiểm fallback.
  - Prompt 5: thêm `OLLAMA_ROUTER_MODEL` (`config/settings.py`, mặc định trống = `OLLAMA_CHAT_MODEL`; `.env.example`, README). `build_notestudy_graph`/`GraphService` nhận `router_provider` tùy chọn cho route và rewrite; `api/main.py` tạo `OllamaChatClient` riêng cho router, Gemini dùng chung client. Thinking Qwen3: `retrieval/ollama_client.py` đã gửi `think: false` và cắt phần trước `</think>` → không cần sửa (chỉ nhận diện tên bắt đầu `qwen3:`; `qwen3.5` sẽ không được tắt thinking). Không tải mô hình. Lệnh đề xuất: `ollama pull qwen3:8b` (Q4_K_M ≈ 5,2 GB, cần ~6–8 GB VRAM). Test `test_router_provider_handles_routing_and_rewrite_only`.
  - Prompt 6: `tests/eval/questions.yaml` (25 câu: fact, multi_chunk, two_topics, out_of_scope, summary, follow_up; `expected` để trống cho người dùng điền). `scripts/run_eval.py` gọi `POST /ask` tuần tự cho gemini và ollama, lưu id, route, retrieval_mode, số trích dẫn, số ý, câu trả lời ra JSON; không chấm điểm tự động, không nằm trong pytest. Thêm `retrieval_mode` vào `AskResponse` (`api/models.py`) và kết quả `GraphService.run`. Cách chạy: khởi động máy chủ ở chế độ cục bộ (`NOTESTUDY_LOCAL_MODE=true`), rồi `.venv/Scripts/python scripts/run_eval.py --providers gemini ollama --out eval-truoc.json`; lặp lại sau thay đổi với tên tệp khác và so sánh. Script dùng `pyyaml` (có trong `.venv` qua phụ thuộc gián tiếp, chưa khai báo trong requirements).
- **Đang làm dở** — Không có.
- **Kiểm tra** — Prompt 0: `.venv/Scripts/python -m pytest -q` → 46 passed (Python hệ thống thiếu `pydantic_settings`, phải dùng `.venv`).; Prompt 1: 51 passed; Prompt 2: 52 passed; Prompt 3: 52 passed; Prompt 4: 54 passed; Prompt 5: 55 passed; Prompt 6: 55 passed
- **Vướng mắc** — Đã áp dụng (1): thêm `OLLAMA_NUM_CTX` (mặc định 8192) và gửi `options.num_ctx` trong mọi lời gọi Ollama; đã áp dụng (4): thêm `pyyaml>=6.0` vào `requirements.txt` và nhóm `dev` của `pyproject.toml`. 55 pytest đạt. Còn chờ: (2) kéo `qwen3:8b` và đặt `OLLAMA_ROUTER_MODEL`; (3) người dùng tự đặt `RERANK_TOP_N=8` trong `.env` thật.
- **Bước tiếp theo** — Người dùng trả lời các câu hỏi trong Vướng mắc; sau đó chạy `scripts/run_eval.py` trên tài liệu thật để so sánh trước/sau.

## Cách cập nhật

1. Khi bắt đầu một yêu cầu cần theo dõi, sao chép mẫu bên dưới vào mục **Prompt đang theo dõi**. Chọn một mã duy nhất và giữ nguyên mã khi người dùng bổ sung yêu cầu cho cùng công việc. Khi thêm mục đầu tiên, xóa dòng thông báo trống.
2. Lưu file sau mỗi mốc có ý nghĩa, chẳng hạn khi sửa xong một phần, có kết quả kiểm tra hoặc gặp vướng mắc. Nếu sắp dừng hoặc gần hết usage, ghi lại ngay phần đang dang dở và bước tiếp theo cụ thể. Mỗi lần cập nhật chỉ sửa mục của prompt mình đang xử lý.
3. Khi tiếp tục, đọc yêu cầu và các điều chỉnh mới nhất của người dùng. Kiểm tra tệp, branch/worktree nếu có, và kết quả đã ghi để xác định phần nào thực sự cần làm lại hoặc kiểm tra lại. Nếu có nhiều mục đang mở và ngữ cảnh chưa xác định được mục cần tiếp tục, hỏi người dùng mã prompt.
4. Dùng trạng thái `Chưa bắt đầu`, `Đang làm`, `Chờ` hoặc `Hoàn tất`. Với mục `Chờ`, ghi rõ điều kiện để tiếp tục. Chỉ đánh dấu `Hoàn tất` khi đã đáp ứng tiêu chí bàn giao và ghi lại kết quả kiểm tra. Nếu chưa chạy kiểm tra, ghi rõ lý do. Khi hoàn tất, chuyển mục sang **Đã hoàn tất**.
5. Ghi tóm tắt yêu cầu và trỏ đến tệp liên quan. Bỏ qua khóa API, token, nội dung `.env` và dữ liệu nhạy cảm khi ghi chú.

## Mẫu cho mỗi prompt

```markdown
### P-YYYYMMDD-01 — Tiêu đề ngắn

- **Trạng thái và cập nhật lần cuối** — Đang làm · YYYY-MM-DD HH:mm (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Mục tiêu, kết quả cần giao và các điều chỉnh mới nhất của người dùng.
- **Workspace và tệp liên quan** — Đường dẫn workspace/worktree, branch nếu có, tệp hoặc dòng cần mở.
- **Đã làm** — Thay đổi đã lưu và quyết định cần nhớ. Ghi rõ tác vụ bên ngoài đã thực hiện nếu có.
- **Đang làm dở** — Phần còn dang dở, bao gồm thay đổi chưa lưu nếu có.
- **Kiểm tra** — Lệnh hoặc thao tác đã chạy, kết quả thực tế và phần còn cần xác minh.
- **Vướng mắc** — Điều kiện đang chờ hoặc ghi “Không có”.
- **Bước tiếp theo** — Việc đầu tiên cần làm và cách xác nhận kết quả. Nếu hoàn tất, ghi “Không còn”.
```

## Đã hoàn tất

### P-20261213-09 — Đánh giá giá trị PR #2 cho workspace hiện tại

- **Hoàn tất · 13/12/2026** — GitHub PR #2 vẫn mở tại 0dc915f. Đã đối chiếu ba tệp với workspace và SQL 006. Commit 75fe15d đã bỏ chia đoạn hai bước. Chỉ nên cân nhắc ghi lô trước trong lúc nhúng lô sau, với hàng đợi giới hạn, chờ lô đầu và hủy khi lỗi. Giữ _index_text, giới hạn song song embedding và kích thước lô riêng. Hai tác vụ ghi vẫn phải chờ khóa cùng Note và tệp.
- **Kiểm tra** — 8/8 pytest batched_index và document_scopes trên workspace. Dùng lại kết quả kiểm thử PR tại P-20261213-06, chưa đo tốc độ thật. Không sửa mã ứng dụng hay gộp nhánh.
- **Nếu triển khai sau** — So sánh thời gian, số request, lỗi 429 và dữ liệu chỉ mục trên cùng tệp. Thay test phụ thuộc sleep bằng đồng bộ Event.

### P-20261213-07 — Tích hợp chọn lọc bốn tính năng NS4

- **Hoàn tất · 13/12/2026** — Nhánh fix/ask-history-save-failure, tham chiếu f78b169 bằng git show/diff. Giữ thay đổi cục bộ (51 tệp đã theo dõi và các tệp mới), Adaptive-v7, RAG và Gmail. Sandbox lỗi khởi tạo nên dùng lệnh được cấp quyền.
- **Bước 0** — 341 pytest đạt, npm run build (tsc + Vite) đạt, git diff --check sạch ngoài cảnh báo LF. Đã đối chiếu thay đổi cục bộ, PR #3 và cơ chế kiểm chứng.
- **Bước 1** — Nhóm passages theo tài liệu và khoảng trang sau kiểm chứng, giữ snippet cũ, mở và focus các nguồn từ nút nhãn. 62 pytest (citations, document scopes, ask history) và tsc đạt. Kiểm tra trình duyệt ở bước 5.
- **Bước 2** — Tiến độ Quiz và Flashcard dùng khóa tài khoản/Note/bài/thời điểm/loại, không lưu bài tạm. Đã kiểm tra Node 4/4, tsc và 17 pytest study/account. Giữ logic ghép danh sách bài và chấm điểm.
- **Bước 3** — Tsc đạt sau sửa kiểu, bổ sung answer_language cho mock. 108 pytest account/history/routing và 3 Node stream đạt, gồm sự kiện từng nhánh, heartbeat, lỗi, 401, ngắt ASGI. JSON và stream dùng chung một lần tạo/lưu đáp án.
- **Bước 4** — Lọc thẻ theo evidence cục bộ, kiểm tra nội dung và trùng lặp giữa tệp, giữ thứ tự, báo số thẻ thiếu. Đã tách dữ liệu mock câu hỏi khác nhau cho fallback và bổ sung kiểm tra trùng liên tệp. 19 pytest study/account và tsc đạt.
- **Bước 5** — 354 pytest, 7 Node, tsc và Vite đạt. Chrome headless 1366×900 và 375×812 trên dist, dữ liệu giả, không lỗi/cảnh báo console. Đã thử Enter, focus, nhiều nguồn, KaTeX, snippet, tiến độ Quiz/thẻ, xóa, đổi Note/tài khoản, ngắt luồng và cảnh báo chưa lưu. Kịch bản phím Enter cần gửi ký tự CR qua CDP.
- **Rà soát cuối** — Chỉnh cuộn, độ tương phản và bảo vệ ký hiệu/toán tử. Mẫu mới cho kiểm tra độ giống có số đạt 0,870 (dưới 0,9), đã chỉnh dữ liệu test để kiểm tra đúng phía trên ngưỡng. Giữ nguyên ngưỡng lọc.
- **Kết quả cuối** — Chạy lại 354/354 pytest, 7/7 Node, tsc, Vite, git diff --check và Chrome đều đạt. Không thực hiện migration, lập chỉ mục, commit hay push. Không gọi dịch vụ AI, Supabase hoặc Gmail thật. Tiến độ lưu riêng trên trình duyệt, câu trả lời cũ giữ snippet. Không còn bước triển khai trong phạm vi yêu cầu.

### P-20261205-08 — Tổng hợp kỹ thuật chia chunk và truy xuất

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-12-05 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Tổng hợp các kỹ thuật đang dùng, có dẫn chiếu mã nguồn và nêu rõ các nhánh chạy thực tế.
- **Workspace và tệp liên quan** — `ingest/`, `graph/`, `retrieval/`, `api/main.py`, `api/account_store.py`, `sql/`.
- **Đã làm** — Tổng hợp chia đoạn thích ứng cho PDF, DOCX và PPTX, luồng vector + BM25 + RRF, nhánh đọc theo lô để tổng hợp và cấu hình `NoOpReranker`. Đối chiếu cách tính điểm giữa chế độ tài khoản và cục bộ.
- **Kiểm tra** — Đối chiếu mã khởi động, cấu hình và RPC SQL. Hai lượt chạy pytest ngoại tuyến không trả kết quả trước khi được dừng. Không gọi dịch vụ thật.
- **Bước tiếp theo** — Không còn trong phạm vi tổng hợp.

### P-20261205-07 — Sửa lỗi kết nối Gemini

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-12-05 01:40 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Khôi phục hỏi đáp qua Gemini và kiểm tra bằng yêu cầu thật.
- **Đã làm** — Sửa mã mô hình chat cục bộ thành `gemini-3.1-flash-lite`. Gemini trả 404 cho mã bị gõ thừa ký tự và 200 cho mã đã sửa. Bổ sung thông báo HTTP 404 chỉ rõ mô hình và biến cấu hình trong `retrieval/gemini_clients.py`. Đã khởi động lại FastAPI.
- **Kiểm tra** — 46 pytest đạt. Câu hỏi mẫu qua FastAPI và Gemini thật trả HTTP 200 và có nội dung. Sau khi khởi động lại, OpenAPI và `/auth/config` qua Vite đều trả HTTP 200.
- **Giới hạn kiểm tra** — Lượt thử Gemini dùng câu hỏi trực tiếp, chưa thử lại câu hỏi có tài liệu trong tài khoản.
- **Bước tiếp theo** — Không còn.

### P-20261205-06 — Đồng bộ landing page với giao diện Notes

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-12-05 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Dùng cùng kiểu thiết kế với Notes cho landing page và các thành phần hiển thị trên trang.
- **Đã làm** — Thay bảng màu xanh lá và Georgia bằng token Notes, nền xanh–đào, Lora và IBM Plex Sans. Dùng lại panel kính, bong bóng chat, nút, ô nhập và hộp thoại Notes. Chỉnh nhãn tệp trên màn hình hẹp và trả focus về nút mở khi thoát hộp thoại tài khoản.
- **Kiểm tra** — TypeScript và Vite build đạt. So ảnh trước/sau ở 1440, 768 và 390 px, thêm 375 px ở bản sau. Design Taste không có lỗi chặn, còn hai nhắc nhở về cỡ chữ của bản xem trước và mép chữ trên mobile. Chrome headless kiểm tra không tràn ngang ở 320 px, điều hướng tính năng, hộp thoại đăng ký/đăng nhập và phím Escape, danh sách Note, tạo và mở Note bằng dữ liệu giả. Phong cách kính và bản xem trước sản phẩm dùng theo giao diện Notes.
- **Bước tiếp theo** — Không còn.

### P-20261205-05 — Khôi phục tạo NoteStudy và kiểm tra Supabase

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-12-05 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Xác nhận chức năng tạo Note đã phục hồi và kiểm tra cấu hình database trên Supabase bằng máy người dùng.
- **Đã làm** — Kiểm tra trực tiếp nhánh `main`. Schema của `sql/004_account_notestudy.sql` đã có trên Supabase. Phiên kiểm tra chỉ chạy truy vấn đọc.
- **Kiểm tra** — 12 kiểm tra SQL đạt, gồm 5 bảng có RLS và chính sách chủ sở hữu, quyền khách, bucket riêng tư, policy Storage, vector 1536 chiều, 3 RPC, trigger, khóa ngoại và dữ liệu đã lưu. Truy vấn chỉ đọc xác nhận chủ Note đọc và tìm được chunk bằng vector còn định danh khác không đọc được Note hoặc chunk. Log thấy tạo Note HTTP 201, mở Note và hỏi đáp HTTP 200. Mở lại Note trong Chrome vẫn thấy phản hồi Ollama và nguồn. FastAPI và Vite chặn khách HTTP 401.
- **Giới hạn kiểm tra** — Đăng ký email bật, Google OAuth chưa bật. Chưa thử tải đồng thời hoặc khôi phục từ bản sao lưu.
- **Bước tiếp theo** — Không còn cho yêu cầu kiểm tra hiện tại.

### P-20261205-04 — Mở đăng ký Supabase trong bản cục bộ

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-12-05 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Khắc phục trạng thái chờ cấu hình Supabase trong hộp thoại tạo tài khoản.
- **Đã làm** — Chuyển khóa công khai sẵn có sang `SUPABASE_PUBLISHABLE_KEY`, giữ khóa backend riêng và nạp lại FastAPI.
- **Kiểm tra** — `/auth/config` trả cấu hình công khai qua FastAPI (8000) lẫn Vite (5173). Supabase xác nhận đăng ký email đang bật, Google chưa bật và `ns_notes` chưa tồn tại. Không tạo tài khoản thử.
- **Bàn giao** — Tải lại trình duyệt để frontend nhận cấu hình. Thiết lập Google và schema tài khoản được hướng dẫn trong `SUPABASE.md`.

### P-20261205-03 — Landing page và dữ liệu Supabase theo tài khoản

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-12-05 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Landing công khai và khi đăng nhập, Google và email, danh sách Note riêng, schema Supabase RLS và Storage, ERD và hướng dẫn cấu hình.
- **Workspace và tệp liên quan** — `frontend/src/Landing.tsx`, `frontend/src/AuthDialog.tsx`, `api/account_routes.py`, `api/account_store.py`, `sql/004_account_notestudy.sql`, `SUPABASE.md`.
- **Đã làm** — Tích hợp Supabase Auth và Google PKCE. Landing hiển thị cùng phần giới thiệu ở hai trạng thái, thêm danh sách Note riêng khi đăng nhập. Workspace giữ tải tệp, tìm kiếm, tổng hợp, hỏi đáp, nguồn và lịch sử. Dữ liệu cũ truy cập qua chế độ cục bộ.
- **Kiểm tra** — 45 pytest và bản dựng Vite đạt. SQL chạy hai lần trên PostgreSQL nhúng với pgvector, kiểm tra hồ sơ tự tạo, RLS hai tài khoản, Storage, tìm vector và xóa dây chuyền. Edge kiểm tra ở 1440, 768 và 390 px, đăng ký, đăng nhập, Google PKCE, mở/tạo/xóa Note và đăng xuất với dịch vụ mô phỏng. Hallmark và Design Taste không còn lỗi chặn. Vite trả HTTP 200 cho landing và HTTP 401 cho khách gọi `/notes`.
- **Bàn giao** — Bản cục bộ đang chạy ở chế độ tài khoản. Môi trường thiếu publishable key. Schema Supabase hosted và OAuth thật cần được kích hoạt theo `SUPABASE.md`.

### P-20261205-02 — Chọn ngôn ngữ đầu ra theo câu hỏi

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-12-05 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Trả lời tiếng Anh cho câu hỏi hoàn toàn bằng tiếng Anh và chọn tiếng Việt hoặc tiếng Anh theo ngữ cảnh yêu cầu mới nhất.
- **Đã làm** — Dùng ngôn ngữ của yêu cầu mới nhất cho câu trả lời, trích dẫn và thông báo thiếu dữ kiện. Ưu tiên yêu cầu rõ ràng về ngôn ngữ đầu ra. Câu tóm tắt tiếng Anh tương đương dùng luồng đọc tài liệu. Giữ ngôn ngữ câu hỏi khi viết lại truy vấn tìm kiếm.
- **Kiểm tra** — 43 pytest đạt. Ollama `qwen3:4b` trả lời đúng ngôn ngữ ở cả luồng trực tiếp và tóm tắt tài liệu mẫu, kể cả khi lịch sử dùng ngôn ngữ khác. FastAPI đã nạp bản sửa và OpenAPI trả HTTP 200. Gemini được kiểm tra qua bộ mô phỏng.
- **Bước tiếp theo** — Không còn.

### P-20261205-01 — Tóm tắt tài liệu bằng Ollama cục bộ

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-12-05 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Sửa lời nhắc tóm tắt trong ảnh để Ollama trả lời bằng tiếng Việt dựa trên tài liệu, có nguồn trích dẫn.
- **Workspace và tệp liên quan** — `graph/builder.py`, `prompts/rag_answer.md`, `tests/test_routing.py`.
- **Đã làm** — Xác nhận lượt 23:58 ngày 04/12 dùng Ollama, bị định tuyến `direct` và không có trích dẫn. Chuyển lời nhắc tóm tắt độc lập vào luồng đọc tài liệu, giữ câu hỏi khi có lịch sử và yêu cầu mô hình viết tiếng Việt kể cả khi nguồn dùng tiếng Anh.
- **Kiểm tra** — 38 pytest đạt. Ollama `qwen3:4b` tóm tắt hai nguồn mẫu tiếng Anh bằng tiếng Việt, trích đúng tên tệp và trang của cả hai, với 0 lượt gọi embedding. FastAPI đã khởi động lại, OpenAPI trả HTTP 200. Chưa chạy lại trên tài liệu thật trong ảnh.
- **Bước tiếp theo** — Không còn.

### P-20261204-11 — Khôi phục lượt lập chỉ mục bị giới hạn Gemini

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-12-04 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Chẩn đoán lỗi trong ảnh và thử lại tệp được người dùng cho phép.
- **Workspace và tệp liên quan** — `retrieval/gemini_clients.py`, `retrieval/retry.py`, `tests/test_gemini_clients.py`.
- **Đã làm** — Xác nhận HTTP 429 khi tạo embedding. Bổ sung chờ theo phản hồi Gemini và thông báo hạn mức. Khởi động lại FastAPI và thử lại đúng tệp sau khi người dùng đồng ý.
- **Kiểm tra** — 37 pytest và build Vite đạt. Sau hai lần chờ, `document (3).pdf` chuyển từ đang lập chỉ mục sang hoàn tất, 17 trang và 99 đoạn.
- **Vướng mắc** — Không có cho tệp đã kiểm tra.
- **Bước tiếp theo** — Không còn.

### P-20261204-11 — Giới hạn hỏi đáp theo tệp được nhắc đến

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-12-04 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Khi hỏi về một tệp trong NoteStudy có nhiều tệp, chỉ truy xuất và trích dẫn tệp đó.
- **Workspace và tệp liên quan** — `api/app.py`, `graph/document_scope.py`, `graph/builder.py`, `prompts/rewrite.md`, `tests/test_notes.py`.
- **Đã làm** — API cung cấp danh sách tài liệu đã lập chỉ mục của note. Tên tệp hoặc tiêu đề khớp duy nhất thiết lập `doc_id` trước khi tìm kiếm và tổng hợp. Câu nối tiếp có thể kế thừa tên từ câu hỏi đã viết lại. Tệp đã chọn trong thư viện được ưu tiên.
- **Kiểm tra** — 36 pytest đạt. Ca tích hợp với ba tệp và dịch vụ mô phỏng xác nhận tên gần giống, tên không dấu, tìm kiếm, tổng hợp, câu nối tiếp, câu hỏi chung và tên tệp không tìm thấy. Sau khi khởi động lại FastAPI, `/openapi.json` và `/notes` qua Vite trả HTTP 200.
- **Bước tiếp theo** — Không còn.

### P-20261204-10 — Hỗ trợ tải DOCX và PPTX

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-12-04 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Nhận DOCX và PPTX cùng PDF, tự lập chỉ mục và hỏi đáp với trích dẫn đúng theo định dạng.
- **Workspace và tệp liên quan** — `ingest/document_extractor.py`, `ingest/service.py`, API tải tệp, giao diện NoteStudy, `tests/test_office_ingest.py` và `README.md`.
- **Đã làm** — Khôi phục phụ thuộc trong môi trường cục bộ và khởi động lại FastAPI. Cập nhật hướng dẫn tải tệp và đọc trích dẫn theo trang PDF, mục Word và số slide PowerPoint.
- **Kiểm tra** — 35 pytest và bản dựng TypeScript/Vite đạt. Ca tích hợp tải và lập chỉ mục DOCX/PPTX, giữ đúng số slide sau slide trống và xác nhận câu trả lời dẫn nguồn mục Word và slide PowerPoint với nhà cung cấp mô phỏng. FastAPI trên cổng 8000 công bố hỗ trợ Office, Vite chuyển `/notes` thành công với HTTP 200.
- **Vướng mắc** — Windows Application Control chặn `lxml` 6.2.x. Môi trường `.venv` cục bộ chạy được với `lxml` 5.4.0. Chưa chạy hỏi đáp tài liệu Office với nhà cung cấp thật.
- **Bước tiếp theo** — Không còn.

### P-20261204-09 — Khôi phục tóm tắt PDF bằng Ollama

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-12-04 15:40 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Câu hỏi tổng hợp trong ảnh trả câu trả lời có nguồn cho PDF đã lập chỉ mục.
- **Workspace và tệp liên quan** — `H:\NoteStudy`, `graph/state.py`, `tests/test_routing.py`.
- **Đã làm** — Xác định Ollama sinh ý với danh sách nguồn rỗng dù đã đọc 48 đoạn. Bắt buộc mỗi ý trả về có ít nhất một mã nguồn, giữ kiểm tra mã thuộc đoạn đã truy xuất. Khởi động lại FastAPI.
- **Đang làm dở** — Không còn.
- **Kiểm tra** — 32 pytest đạt. Dùng Ollama trên chính PDF trong ảnh với lịch sử có câu trả lời thiếu thông tin, nhận 23 ý có nguồn trên trang 1–9 sau khi đọc 48 đoạn. Lượt thử chạy trực tiếp luồng hỏi đáp và không ghi lịch sử. Vite gọi `/notes` qua backend mới thành công.
- **Vướng mắc** — Không xác minh được Gemini thật vì cấu hình hiện tại thiếu khóa Gemini. Ca Gemini mô phỏng đạt trong bộ kiểm thử.
- **Bước tiếp theo** — Không còn trong phạm vi sửa Ollama.

### P-20261204-08 — Quản lý nhiều NoteStudy

- **Trạng thái và cập nhật lần cuối** — Hoàn tất.
- **Yêu cầu và tiêu chí bàn giao** — Quản lý nhiều note, lập chỉ mục tự động theo tệp, hỏi đáp trên nhiều PDF, bỏ khoảng trang, lưu và xóa lịch sử riêng.
- **Workspace và tệp liên quan** — API FastAPI, SQLite tại `.notestudy/notes.sqlite3`, chỉ mục Supabase, giao diện React/Vite, kiểm thử và README.
- **Đã làm** — Thêm quản lý note và workspace riêng, chuyển hai PDF cũ vào note “Tài liệu hiện có” bằng nhãn phạm vi. Lưu PDF tải mới và hàng đợi, tiếp tục sau khởi động lại, lưu câu hỏi, câu trả lời, mốc giờ và nguồn. Xóa note xóa file, lịch sử và chỉ mục qua nhãn riêng. Xóa lịch sử giữ PDF.
- **Kiểm tra** — 30 pytest và build Vite đạt. Kiểm tra desktop 1440 px và điện thoại 390 px. Gemini thật trích dẫn cả hai PDF giả lập cùng note. Xác minh cả hai note thử đã xóa trên API và Supabase, hai PDF cũ vẫn còn.
- **Vướng mắc** — Đã ẩn khóa khỏi biểu diễn chẩn đoán và tắt nạp `.env` trong fixture sau khi một lần chạy pytest làm hiện khóa Gemini.
- **Bước tiếp theo** — Không còn trong phạm vi triển khai.

### P-20261204-07 — Bao phủ ý chính trong câu hỏi tổng hợp PDF

- **Trạng thái và cập nhật lần cuối** — Hoàn tất.
- **Yêu cầu và tiêu chí bàn giao** — Câu hỏi yêu cầu toàn bộ ý chính bao phủ các phần của PDF và có nguồn từng ý.
- **Workspace và tệp liên quan** — `graph/builder.py`, `prompts/router.md`, `prompts/rag_answer.md`, `tests/test_routing.py`, giao diện và API NoteStudy.
- **Đã làm** — Tách câu hỏi tổng hợp khỏi truy xuất tối đa năm đoạn. Đọc các đoạn theo tài liệu và khoảng trang bằng RPC có sẵn, sắp xếp theo trang, tổng hợp theo lô và xác thực nguồn. Giới hạn một lượt tám lô và 96 đoạn, báo rõ khi còn phần chưa xử lý. Khởi động lại FastAPI.
- **Kiểm tra** — 29 pytest và build Vite đạt. Gemini trả đủ bảy ý từ bảy trang giả lập. RPC thật trả rỗng đúng kỳ vọng với phạm vi ngoài tài liệu. API mới đã khởi động và thư viện qua Vite trả hai tài liệu.
- **Vướng mắc** — Không có.
- **Bước tiếp theo** — Không còn.

### P-20261204-06 — Bố cục câu trả lời trong NoteStudy

- **Trạng thái và cập nhật lần cuối** — Hoàn tất.
- **Yêu cầu và tiêu chí bàn giao** — Câu trả lời có tiêu đề, phân mục và khoảng cách dễ đọc, giữ trích dẫn cạnh từng ý.
- **Workspace và tệp liên quan** — `frontend/src/App.tsx`, `frontend/src/styles.css`, `prompts/direct_answer.md`, `prompts/rag_answer.md`, `graph/state.py`, `graph/citations.py`.
- **Đã làm** — Nhóm các ý PDF theo tiêu đề tùy chọn sau khi xác thực nguồn. Hiển thị đoạn, danh sách và tiêu đề Markdown cho câu trả lời trực tiếp. Giữ mục nguồn có thể mở rộng.
- **Kiểm tra** — 25 pytest, TypeScript và build Vite đạt. Kiểm tra ở 1440 và 390 px với phản hồi phân mục, phản hồi ngắn, dữ liệu cũ, nguồn mở rộng và nội dung Markdown không tin cậy. Sau khi khởi động lại FastAPI, thư viện qua Vite trả một tài liệu và câu hỏi trực tiếp Gemini trả hai tiêu đề.
- **Vướng mắc** — Không có.
- **Bước tiếp theo** — Không còn.

### P-20261204-05 — Khôi phục kết nối NoteStudy

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-12-04 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Xử lý lỗi thư viện, tải PDF và hỏi đáp trong giao diện đang chạy.
- **Workspace và tệp liên quan** — `H:\NoteStudy`, môi trường `.venv`, Vite 5173, FastAPI 8000.
- **Đã làm** — Tìm ra backend chưa chạy vì Windows chặn thư viện nhị phân của `uuid-utils 0.20.0`. Cài bản PyPI tương thích 0.19.0 vào `.venv` hiện có. Khôi phục FastAPI và Ollama trên localhost.
- **Đang làm dở** — Không còn.
- **Kiểm tra** — 25 test offline đạt. Qua Vite, danh sách tài liệu trả 200 và có một tài liệu, yêu cầu tải thiếu tệp trả 400 đúng kỳ vọng, câu chào qua Gemini và Ollama đều trả 200.
- **Vướng mắc** — Không có với môi trường cục bộ hiện tại.
- **Bước tiếp theo** — Không còn.

### P-20261204-04 — Thiết kế lại NoteStudy theo phong cách glassmorphism

- **Trạng thái và cập nhật lần cuối** — Hoàn tất.
- **Yêu cầu và tiêu chí bàn giao** — Thiết kế lại NoteStudy theo glassmorphism, xây dựng bằng React, TypeScript và Vite.
- **Workspace và tệp liên quan** — `frontend/src`, `frontend/vite.config.ts`, `api/app.py`, `pyproject.toml`, `README.md`.
- **Đã làm** — Hai mặt kính trên nền xanh băng và hồng đào, bảng thư viện riêng trên điện thoại, minh họa tài liệu lấy cảm hứng Hairline. Dùng các mẫu hội thoại và trích dẫn Astryx để tham chiếu bố cục, Hallmark và Design Taste để kiểm tra. Vite phát triển qua proxy cùng nguồn gốc và xuất bản build cho FastAPI.
- **Đang làm dở** — Không còn.
- **Kiểm tra** — TypeScript và build Vite đạt. Trình duyệt qua dev và preview với API giả lập kiểm tra tải PDF, lọc trang, thử lại thư viện, gợi ý, Gemini 503, nháp, Ollama, lịch sử và trích dẫn mở rộng. FastAPI phục vụ HTML và hai tài nguyên có mã băm, tài nguyên thiếu trả 404.
- **Đánh giá bố cục** — Đã xem desktop 1440, tablet 768 và điện thoại 390 px. Design Taste giảm khoảng trống được đo trong hội thoại desktop từ 260 xuống 124 px, còn 0 lỗi. Hai cảnh báo còn lại đến từ việc giới hạn độ rộng đọc và dành chỗ cho hội thoại khi chưa có tin nhắn. Hallmark rà mã nguồn có 0 lỗi và cảnh báo về kính mờ theo yêu cầu.
- **Vướng mắc** — Windows Application Control chặn DLL `uuid_utils` khi thu thập pytest backend. Hallmark chạy kiểm tra nguồn, phần render riêng yêu cầu Puppeteer; đã kiểm tra ảnh bằng trình duyệt Edge của Design Taste.
- **Bước tiếp theo** — Không còn trong phạm vi giao diện.

### P-20261204-03 — Cài Astryx, Hallmark và Hairline

- **Trạng thái và cập nhật lần cuối** — Hoàn tất.
- **Yêu cầu và tiêu chí bàn giao** — Cài công cụ từ ba repo GitHub đã chỉ định.
- **Workspace và tệp liên quan** — `H:\NoteStudy\.agents\skills`, marketplace Astryx và cấu hình Codex cấp người dùng.
- **Đã làm** — Cài và bật plugin `astryx@astryx` 0.1.0, cài CLI Astryx 0.7.18 cấp người dùng, cài các skill `hallmark`, `hairline-create` và `hairline-adopt` cấp dự án.
- **Đang làm dở** — Không còn.
- **Kiểm tra** — Codex báo plugin đã cài và bật. Lệnh `astryx search button --limit 1` trả về `Button`. Đã xác nhận tên trong cả ba tệp `SKILL.md` của dự án.
- **Vướng mắc** — Không có.
- **Bước tiếp theo** — Không còn.

### P-20261204-01 — Chuyển mã giao diện vào frontend

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-12-04 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Gom toàn bộ mã giao diện hiện tại vào `frontend` ở gốc dự án, phục vụ tại `/`.
- **Workspace và tệp liên quan** — `H:\NoteStudy`, `frontend/index.html`, `api/app.py`, `pyproject.toml`, `README.md`.
- **Đã làm** — Di chuyển tệp chứa HTML, CSS và JavaScript. Cập nhật đường dẫn phục vụ, khai báo tệp trong gói Python và bổ sung vị trí mã trong README.
- **Đang làm dở** — Không còn trong phạm vi di chuyển.
- **Kiểm tra** — Kiểm tra riêng hàm phục vụ giao diện qua Starlette: HTTP 200, `text/html`, SHA-256 trùng tệp gốc. Kiểm tra cấu hình đóng gói trỏ đúng tệp.
- **Vướng mắc** — Chưa chạy toàn bộ pytest hoặc dựng wheel. `.venv` trỏ tới Python 3.10 đã thiếu và các phụ thuộc nhị phân hiện có không tương thích Python 3.13.
- **Bước tiếp theo** — Không còn trong phạm vi di chuyển.

### P-20261204-02 — Skeleton hệ thống NoteStudy

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-12-04 12:37 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Phác thảo cây thư mục, thành phần, luồng xử lý và API theo mã nguồn hiện tại.
- **Workspace và tệp liên quan** — H:\NoteStudy, các thư mục api, graph, ingest, retrieval và sql.
- **Đã làm** — Đối chiếu điểm khởi chạy, giao diện, API, luồng ingest, luồng hỏi đáp và schema Supabase.
- **Đang làm dở** — Không còn trong phạm vi mô tả kiến trúc.
- **Kiểm tra** — Đã xác nhận cấu trúc qua mã nguồn. pytest dừng khi import uuid_utils do Windows Application Control chặn DLL, kể cả khi tắt tự nạp plugin.
- **Vướng mắc** — Môi trường chặn bộ kiểm thử.
- **Bước tiếp theo** — Không còn.

### P-20261203-04 — Thiết kế lại giao diện NoteStudy

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-12-03 23:53 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Thiết kế lại UI/UX bằng Taste Skill và kiểm tra các thao tác thư viện, bộ lọc, hỏi đáp và xem trích dẫn.
- **Workspace và tệp liên quan** — `H:\NoteStudy\api\static\index.html`.
- **Đã làm** — Dùng Framed sheet (seed 495645001), nền xanh xám, mặt giấy trắng và IBM Plex Sans. Câu hỏi định hướng là “Tôi có thể hỏi gì từ tài liệu này và kiểm chứng ở trang nào?”. Thư viện mở riêng trên thiết bị nhỏ, phạm vi hiện cạnh tiêu đề, ô hỏi luôn ở cuối màn hình, gợi ý điền được vào ô hỏi và cụm trích dẫn mở rộng theo trang. Khi Gemini trả 503, bản nháp được giữ và có nút đổi sang Ollama.
- **Đang làm dở** — Không còn.
- **Kiểm tra** — Lint Taste Skill và kiểm tra cú pháp JavaScript đạt. Đã xem ảnh trước và sau ở 1440, 768 và 390 px. Inspector cuối có 0 lỗi và 1 cảnh báo khoảng trống 177 px dành cho hội thoại chưa có tin nhắn; cảnh báo 259 px trước chỉnh đã giảm. Kiểm tra trình duyệt đạt với mở thư viện, tải lại danh sách, tải PDF giả lập, lọc trang, lưu nháp và đổi model khi lỗi. Backend thật ở cổng 8000 trả lời qua Ollama với PDF đã lập chỉ mục, trích dẫn trang 3 và mở được đoạn nguồn.
- **Vướng mắc** — Không có.
- **Bước tiếp theo** — Không còn trong phạm vi thiết kế.

### P-20261203-03 — Kiểm tra gián đoạn Gemini

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-12-03 23:33 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Xác định lỗi Gemini trong NoteStudy và kiểm tra đường hỏi đáp qua Ollama.
- **Workspace và tệp liên quan** — `H:\NoteStudy`, `api/main.py`, `retrieval/gemini_clients.py`.
- **Đã làm** — Gọi `/ask` trên backend đang chạy ở cổng 8000 bằng câu chào và câu hỏi tài liệu mẫu. Giữ cấu hình ứng dụng.
- **Đang làm dở** — Không còn trong phạm vi chẩn đoán.
- **Kiểm tra** — Chat Gemini trả HTTP 503 sau khi thử lại, ngay với câu chào. Ollama trả HTTP 200 cho câu chào và cho câu hỏi PDF, có trích dẫn. Lượt PDF dùng thành công Gemini Embedding.
- **Vướng mắc** — Chat Gemini đang gián đoạn. Chưa xác định nguyên nhân ở phía nhà cung cấp.
- **Bước tiếp theo** — Không còn trong phạm vi chẩn đoán.

### P-20261203-02 — Thử Qwen3.5 4B trên Ollama

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-12-03 23:15 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Chạy thử Qwen3.5 4B trên máy, đo tốc độ và kiểm tra tác vụ hỏi đáp PDF tiếng Việt của NoteStudy.
- **Workspace và tệp liên quan** — `H:\NoteStudy`, `H:\Ollama`, `retrieval/ollama_client.py`, `prompts/rewrite.md`.
- **Đã làm** — Khởi chạy Ollama 0.40.19 với context 4.096 token và tải `qwen3.5:4b` bản Q4_K_M (3,3 GB). Chạy đối chiếu với Qwen3 4B bằng prompt của NoteStudy và đoạn trích giả lập. Cấu hình ứng dụng chưa được chỉnh.
- **Đang làm dở** — Không còn trong phạm vi thử model.
- **Kiểm tra** — Ba cấu hình đều đạt 6/6 ca qua API Ollama. Qwen3.5 4B nằm hoàn toàn trên RTX 5060, khoảng 2,9 GiB bộ nhớ model theo Ollama. Viết lại câu hỏi nối tiếp mất 12,67 giây với suy luận mặc định, 0,47 giây với `think=false` và 0,51 giây với Qwen3 4B. Sinh câu trả lời trích dẫn lần lượt mất 10,24, 1,01 và 0,83 giây khi model đã nạp. Chưa chạy luồng `/ask` với PDF thật.
- **Vướng mắc** — Không có.
- **Bước tiếp theo** — Không còn trong phạm vi thử model.

### P-20261203-01 — Cài skill Ponytail cho Codex

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-12-03 22:55 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Cài skill Ponytail từ GitHub và cập nhật `AGENTS.md` của NoteStudy để Codex biết khi nào nên dùng.
- **Workspace và tệp liên quan** — `H:\NoteStudy\AGENTS.md`, `C:\Users\Khiem\.codex\skills\ponytail\SKILL.md`.
- **Đã làm** — Cài skill chính từ `DietrichGebert/ponytail` vào thư mục skill cá nhân. Bổ sung hướng dẫn dùng `$ponytail` khi làm việc với mã trong NoteStudy.
- **Đang làm dở** — Không còn.
- **Kiểm tra** — Trình cài đặt trả mã 0, tệp đã cài có khai báo `name: ponytail` và `AGENTS.md` có mục hướng dẫn mới.
- **Vướng mắc** — Không có.
- **Bước tiếp theo** — Không còn.

### P-20261130-05 — Giữ chi tiết kỹ thuật trong câu trả lời PDF

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-11-30 21:29 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Sửa trường hợp có nguồn trang 7 nhưng câu trả lời bỏ sót cơ chế xác nhận trong PDF.
- **Workspace và tệp liên quan** — `H:\NoteStudy`, `graph/builder.py`, `prompts/rag_answer.md`, `tests/test_e2e.py`.
- **Đã làm** — Giữ lịch sử cho bước định tuyến và viết lại câu hỏi. Bước trả lời PDF dùng câu hỏi độc lập và đoạn trích hiện tại. Bổ sung hướng dẫn nêu hành động thực tế, hệ thống thực hiện và tín hiệu xác nhận khi nguồn mô tả. Khởi động lại backend trên cổng 8001.
- **Đang làm dở** — Không còn.
- **Kiểm tra** — 25 test offline và lint đạt. Hai lượt gọi API với Ollama, có và không có câu trả lời cũ trong lịch sử, đều trả HTTP 200 và nêu bên nhận lưu vào SQLite rồi trả `chat_ack` với cùng `message_id`, dẫn nguồn trang 7.
- **Vướng mắc** — Không có.
- **Bước tiếp theo** — Không còn.

### P-20261130-04 — Tra PDF cho câu hỏi về trạng thái tin nhắn

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-11-30 21:25 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Sửa trường hợp Ollama trả lời thiếu chi tiết và nguồn trong ảnh. Câu hỏi về trạng thái của ứng dụng cần tra PDF, câu chào vẫn được trả lời trực tiếp.
- **Workspace và tệp liên quan** — `H:\NoteStudy`, `prompts/router.md`.
- **Đã làm** — Tái hiện trường hợp Ollama chọn `direct` dù đã giới hạn phạm vi tài liệu. Làm rõ quy tắc tra PDF với trạng thái, hành vi, quy trình riêng của hệ thống và khởi động lại NoteStudy trên cổng 8001.
- **Đang làm dở** — Không còn.
- **Kiểm tra** — 25 test offline đạt. Năm tình huống phân luồng trên Ollama thật đạt, gồm câu hỏi trong ảnh với và không có phạm vi, câu chào, câu tính toán, câu hỏi về quy trình. API NoteStudy trả 200, nhánh `pdf`, có chi tiết lưu SQLite và trích dẫn trang 7 của PDF mẫu đã lập chỉ mục.
- **Vướng mắc** — Không có.
- **Bước tiếp theo** — Không còn.

### P-20261130-03 — Chọn mô hình trong giao diện hỏi đáp

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-11-30 21:17 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Cho phép chọn Gemini hoặc Ollama ngay trong giao diện hỏi đáp.
- **Workspace và tệp liên quan** — `H:\NoteStudy`, `api/static/index.html`, `retrieval/ollama_client.py`, `tests/test_e2e.py`, `README.md`.
- **Đã làm** — Codex hoàn thiện bộ chọn sau khi Antigravity trả lỗi 503. Gemini là mặc định khi tải trang. Giao diện giữ lịch sử riêng và hiện tên nhà cung cấp trên mỗi câu trả lời. Sửa xử lý phản hồi Qwen3 có phần suy luận đi kèm. Đã khởi động lại NoteStudy.
- **Đang làm dở** — Không còn.
- **Kiểm tra** — 25 test offline, lint và kiểm tra JavaScript đạt. Đã xem bố cục trên trình duyệt, chọn Ollama và nhận câu trả lời tiếng Việt. Gemini nhận yêu cầu nhưng dịch vụ báo tạm gián đoạn sau nhiều lần thử. Xác nhận giao diện mở lại bộ chọn và chuyển về Ollama thành công.
- **Vướng mắc** — Gemini gián đoạn ở lượt thử trực tiếp. Việc gửi đúng lựa chọn Gemini đã được kiểm tra bằng phản hồi mô phỏng.
- **Bước tiếp theo** — Không còn trong phạm vi bộ chọn frontend.

### P-20261130-02 — Chọn Gemini hoặc Ollama cho hỏi đáp

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-11-30 21:05 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Chọn Gemini hoặc Ollama cho từng yêu cầu hỏi đáp qua backend, dùng Gemini mặc định, dùng chung chỉ mục hiện có và tải Ollama về ổ H.
- **Workspace và tệp liên quan** — `H:\NoteStudy`, `api/app.py`, `api/main.py`, `retrieval/ollama_client.py`, `graph/builder.py`, `prompts`, `README.md`.
- **Đã làm** — Antigravity viết adapter, Codex rà soát xử lý lỗi và loại nội dung chat khỏi log lỗi. Bổ sung `chat_provider` cho `POST /ask`, mã trích dẫn ngắn ánh xạ về chunk thật và ví dụ viết lại câu hỏi nối tiếp. Tăng thời gian chờ Ollama mặc định lên 240 giây sau khi lần nạp GPU đầu tiên vượt ngưỡng cũ. Xác minh SHA-256 của gói Ollama v0.40.19, giải nén ở `H:\Ollama` và tải `qwen3:4b` vào `H:\Ollama\models`. Ollama chạy ở 127.0.0.1:11434 với tính năng cloud tắt.
- **Đang làm dở** — Không còn.
- **Kiểm tra** — 25 test offline và lint đạt. Bản cuối chạy ở cổng 8001, web và cả hai nhà cung cấp trả HTTP 200 với câu chào mẫu. Ollama thật viết lại được câu hỏi nối tiếp và trích dẫn đúng trang 2 từ PDF tổng hợp dùng kho giả lập. Danh sách Supabase còn một tài liệu.
- **Vướng mắc** — Không có. Lựa chọn nhà cung cấp ở backend và trang thử API. Giao diện chat dùng mặc định Gemini.
- **Bước tiếp theo** — Không còn trong phạm vi backend và cài Ollama.

### P-20261130-01 — Chia đoạn PDF thích ứng tự động

- **Trạng thái và cập nhật lần cuối** — Hoàn tất · 2026-11-30 20:18 (UTC+7).
- **Yêu cầu và tiêu chí bàn giao** — Tự chọn giữa cắt cố định, đệ quy, theo cấu trúc và ngữ nghĩa khi tải PDF. Giữ trang nguồn và không thêm thao tác chọn kỹ thuật.
- **Workspace và tệp liên quan** — `H:\NoteStudy`, `ingest/adaptive_chunker.py`, `ingest/service.py`, `sql/003_adaptive_chunking.sql`, `tests/test_adaptive_chunker.py`.
- **Đã làm** — Nối bộ chia của Antigravity vào ingest, sửa phân vùng bảng nhiều dòng và giới hạn ngữ nghĩa không làm mất văn bản. Áp dụng migration 003 lên Supabase và khởi động lại web ở cổng 8001. Tải lại PDF cũ để cập nhật chỉ mục theo cùng mã tài liệu.
- **Đang làm dở** — Không còn.
- **Kiểm tra** — 25 test offline và lint đạt. PostgreSQL nhúng xác nhận quyền RPC, nâng cấp, ghi nguyên tử, chống trùng, rollback và hai nhánh truy xuất. PDF mẫu xử lý cục bộ giữ cả năm bước truyền tệp trong một đoạn ở trang 8. Web và danh sách tài liệu trả HTTP 200. RPC phiên bản chỉ mục đọc được tài liệu có sẵn.
- **Vướng mắc** — Không có. PDF mẫu chỉ được kiểm tra cục bộ, bản ghi Supabase có sẵn được giữ ở phiên bản trước cho đến khi tải lại.
- **Bước tiếp theo** — Không còn.

## Prompt để tiếp tục trong phiên khác

> Đọc `BLUEPRINT.md` và tiếp tục mục `<mã hoặc tiêu đề prompt>`. Đối chiếu mốc đã lưu với workspace hiện tại, làm từ **Bước tiếp theo** và cập nhật file sau mốc tiếp theo.

### P-20261206-08 — Lỗi 7: bộ chia đoạn coi văn bản căn đều là bảng

- **Trạng thái và cập nhật lần cuối** — Tạm dừng: hết hạn mức Gemini (2026-12-06)
- **Đã làm** — Commit `29f6007` đã push lên `origin/main`. `ingest/adaptive_chunker.py`: dòng có khoảng trắng rộng chỉ là hàng bảng khi vị trí bắt đầu các cột trùng (±1 ký tự) với hàng bảng kề bên (`_same_table`); văn bản căn đều có khoảng trắng rộng nhưng không thẳng cột. Chỉ dùng layout text khi trang có ít nhất hai hàng thẳng cột; dòng văn xuôi được gộp khoảng trắng.
- **Kiểm tra** — `pytest -q` 79 passed; `test_justified_prose_is_not_split_into_table_cells` thất bại khi bỏ điều kiện thẳng cột. Test bảng cũ đổi sang hàng thẳng cột như bản trích thật. Trên PDF thật (`H:/NoteStudy_diag/pipe_check.py`): WorkspaceAI 40 dòng văn xuôi bị chèn " | " → 0, chỉ còn " | " ở mục lục, danh mục hình/bảng, bảng UC-01; bảng frame của Report Socket giữ nguyên.
- **Đo** (`eval_v7.jsonl`, Ollama 2 lượt W01–W17): 26/34 so với 28/34 trên dump cũ. W04 sai → đạt 2/2; W05, W17 đạt → trượt. Đo lại 3 lượt (`eval_v7_ab.jsonl`): dump cũ 6/6, bản chia mới 0/6 — tụt thật, không phải dao động. W05: đoạn "digest" vẫn hạng 1 khi truy xuất, model bỏ chi tiết. Gemini W04 vẫn trượt (dịch "statuses").
- **Vướng** — Dump cũ được chia bằng chunker cũ hơn HEAD, nên chưa tách được phần do sửa lỗi 7. Chia lại bằng chunker HEAD (`chunks_workspace_v6.json`) thất bại: hết hạn mức embedding Gemini trong ngày.
- **Trạng thái** — Bản sửa nằm trong working tree, chưa commit, chưa push. Không nên tải lại WorkspaceAI cho tới khi đo xong.
- **Bước tiếp theo** — Khi hạn mức làm mới: chia lại bằng chunker HEAD (bỏ bản sửa), đo W04, W05, W17 × 3 trên v6 và v7; nếu v6 cũng tụt thì nguyên nhân là các thay đổi chunker trước đó, không phải lỗi 7.

### P-20261206-09 — So sánh model embedding: Gemini và Qwen3-Embedding-4B (local)

- **Trạng thái và cập nhật lần cuối** — Xong (2026-12-06)
- **Đã làm** — Tải `qwen3-embedding:4b` (Q4_K_M, 2,5 GB) vào Ollama (`H:\Ollama\models`). Script `H:/NoteStudy_diag/embed_compare.py`: chỉ so truy xuất, cùng đoạn (dump cũ), cùng truy vấn (câu độc lập trong `eval_final_gemini.jsonl`), cùng BM25; đo page@8 và ideas@8 cho vector và hybrid. Không sửa mã app.
- **Kết quả Qwen** (30 câu): 1536 chiều vector 29/30, 96%; hybrid 28/30, 94%. 2560 chiều: vector 28/30, 94%; hybrid 28/30, 93%.
- **Kết quả Gemini** (key project mới trong `eval.env`): vector 30/30, 100%; hybrid 29/30, 99%. Qwen-1536 hybrid kém hơn ở S12 (0,75), W09 (0,67), W02 (0 — không tìm được ý nào); hơn ở S10 (1,0 so với 0,75).
- **Kết luận** — Giữ `gemini-embedding-001`. Không đổi mã app.

### P-20261206-10 — Thông báo lỗi khi mạng tới Supabase chập chờn

- **Trạng thái và cập nhật lần cuối** — Xong, chưa commit (2026-12-06)
- **Nguyên nhân** — Tải tệp lên lỗi "Không thể kết nối đến Supabase": đường tải lên tới Supabase chậm (0,3 Mbit/s, ngắt kết nối với tệp 0,5–2 MB) trong khi Cloudflare 18–49 Mbit/s; status.supabase.com không có sự cố. Mọi lỗi mạng (kể cả hết giờ 25 s) đều báo cùng một câu.
- **Đã làm** — `AccountStore.request` tách ba trường hợp: hết thời gian chờ (504, "phản hồi quá chậm"), không kết nối được (503), kết nối bị ngắt giữa chừng (503); log ghi loại lỗi httpx. Test `test_supabase_network_failures_get_distinct_messages` (thất bại trên mã cũ). `pytest -q` 80 passed.
- **Chưa làm** — Không đổi thời gian chờ tải tệp (25 s).

### P-20261206-11 — Sửa mục 1 và 2 của lần rà soát

- **Trạng thái và cập nhật lần cuối** — Xong, chưa commit (2026-12-06)
- **Mục 1** — `graph/builder.py` `vector_search`: khi Gemini embedding lỗi (`ExternalServiceError`, ví dụ hết hạn mức), ghi log `vector_search_skipped` và trả danh sách rỗng cho mỗi truy vấn; tìm theo từ khóa vẫn chạy. Test `test_keyword_search_answers_when_the_embedding_service_fails` (thất bại khi bỏ nhánh). Chạy thật bằng Ollama với key app đang hết hạn mức: S01, S06, W06, W08 đều trả lời, không lỗi; W06 thiếu "25 MiB", W08 thiếu "dùng một lần" (W08 vốn trượt).
- **Mục 2** — `api/account_store.py` `save_file`: thời gian chờ 120 s riêng cho bước gửi tệp, thử lại tối đa 3 lần khi lỗi mạng (503/504), cách nhau 2 s rồi 4 s; lỗi HTTP từ Supabase (502) không thử lại. Test `test_file_upload_is_resent_after_a_dropped_connection` (thất bại khi chỉ thử một lần). `pytest -q` 82 passed.

### P-20261206-12 — Thiết kế lại giao diện theo design-taste-frontend

- **Trạng thái và cập nhật lần cuối** — Xong phần trang chủ, chưa commit (2026-12-06). Bản sao `frontend/src` và `index.html` trước khi sửa: `H:/NoteStudy_diag/frontend_backup/`.
- **Bốc thăm (skill)** — kind software; hero `collage`; palette `cool-white-slate` (nền #f7f9fa, chữ #1f3038, teal #0d7480); phông Mona Sans + Geist Mono (có bộ chữ tiếng Việt; Outfit, Instrument Sans, Host Grotesk không có nên bỏ); close `close-word`; footer `footer-dark`; rhythm `space`; buttons `solid`.
- **Đã làm** — `styles.css`: token mới cho toàn app (bỏ nền sương mù và kính mờ), nút nhích lên khi hover, nhấn xuống khi bấm, tôn trọng reduced-motion. `index.html`: phông mới, theme-color. `Landing.tsx` + `landing.css` viết lại: thanh nav cố định, hero có cửa sổ ứng dụng trên nền sáng và thẻ nguồn, danh sách NoteStudy khi đã đăng nhập, 4 thẻ tính năng có mảnh giao diện, mục câu hỏi thường gặp, phần kết nền tối với chữ NoteStudy lớn. Giữ nguyên luồng đăng nhập, mở sổ tay, AuthDialog, NoteManagement, NoteWorkspace.
- **Kiểm tra** — `tsc --noEmit` và `npm run build` đạt. Ảnh chụp 1440 và 390 bằng `shoot.mjs`: các mục cao 0,92 / 1,09 / 0,73 / 0,68 màn hình.
- **Chưa làm** — Không chép bộ kit JS/CSS của skill vào `public/assets` (nó khởi chạy lúc DOMContentLoaded, trước khi React vẽ, và trùng class `.btn`, `.sr-only`, `.is-open`), nên không chạy gate/copy-lint của skill. Chưa có moment (`marquee-row` được bốc nhưng không có nội dung thật để chạy). Màn hình NoteWorkspace chỉ đổi theo token, chưa chụp kiểm tra vì cần backend đang chạy.

### P-20261206-13 — Sửa lỗi tồn đọng trước khi làm quiz/flashcard/mindmap

- **Trạng thái và cập nhật lần cuối** — A/B lỗi 7 xong, chờ người dùng quyết giữ bản sửa và commit (2026-12-06)
- **Mục 5 của lần rà soát bị loại** — `compute_doc_id` băm cả `embedding_model` (`ingest/chunker.py:21`), nên tệp dưới model khác có `doc_id` khác; không có xung đột dẫn tới IndexError như đã báo.
- **Lỗi 7, A/B** — Script `H:/NoteStudy_diag/rechunk_ab.py <chunker.py> <old.json> <out.json> <pdf>` chia lại `WorkspaceAI_Report_Template_Cover.pdf` (Downloads) bằng bộ chia HEAD (`head_adaptive_chunker.py`) và bộ chia đã sửa, cùng key `eval.env`. Bị chặn: "Gemini daily quota exhausted". Khi có hạn mức: chạy hai lệnh rechunk ra `chunks_ws_head.json`, `chunks_ws_fix.json`, rồi `python -m evals.run_eval --dump ... --provider ollama --runs 3 --only W04,W05,W17` cho từng bản.
- **Chờ người dùng** — Đồng ý commit mục 2 (`api/account_store.py`, `tests/test_account_routes.py`).
- **Kết quả A/B lỗi 7** (key `.env` đã bật thanh toán; `chunks_ws_head.json` 151 đoạn, `chunks_ws_fix.json` 122 đoạn; `eval_e7_full.jsonl`, W01–W17, 1 lần mỗi câu): Ollama 14/17 cả hai (bản sửa đạt W04, trượt W05); Gemini 16/17 cả hai (W04 trượt ở cả hai, nhưng bản sửa đã dẫn đúng trang). Đoạn chứa ý W05 giống nhau ở hai bản; bản sửa vẫn tìm được trang 15, mô hình chỉ viết thiếu ý digest. Ollama trả lời gần như cố định nên 3 lần chạy không phải 3 mẫu độc lập. `pytest -q` 82 passed.
- **Mục 7 (xong, chưa commit)** — Xóa `scripts/run_eval.py` và `tests/eval/questions.yaml` (bộ eval cũ gọi `POST /ask`, chỉ dùng lẫn nhau); bộ thay thế là `evals/`. `pytest -q` 82 passed.
- **Mục 4 (xong, chưa commit)** — `embed_query(text)` thay bằng `embed_queries(texts)` (interface, `GeminiEmbeddingClient`, mock trong `tests/conftest.py`, `tests/test_routing.py`, `tests/test_gemini_clients.py`, `CachedEmbedder` trong `evals/run_eval.py`); `vector_search` gửi mọi biến thể câu hỏi trong một lần `batchEmbedContents`. Đo thật: vector theo lô và vector gọi riêng có cosine 1,000000 (4 câu); eval Gemini W01–W17 trên `chunks_ws_fix.json`: 16/17, ý 92%, giống hệt trước khi gộp. `pytest -q` 82 passed.
- **Mục 6 (chờ đồng ý)** — `ns_commit_index` nhận mọi đoạn trong một RPC, khoảng 21 KB mỗi đoạn (vector dạng chữ chiếm phần lớn), WorkspaceAI 122 đoạn ≈ 2,6 MB. Tệp chữ dày 25 MB có thể ra hàng nghìn đoạn, hàng chục MB, dễ vượt thời gian chờ 25 s của httpx hoặc statement_timeout của Supabase; chưa đo được ngưỡng thật. Đề xuất: đo bằng một tệp lớn trước; nếu hỏng thì thêm migration `005` với RPC ghi đoạn theo lô khi tệp đang `indexing` (tìm kiếm chỉ đọc tệp `ready` nên đoạn dở dang không lộ ra), `ns_commit_index` chỉ còn chuyển trạng thái.

### P-20261207-01 — Chọn tệp dùng trong note (ô tick) và xóa tệp khỏi note

- **Trạng thái và cập nhật lần cuối** — Xong, chưa commit; chưa thử trên giao diện thật (2026-12-07)
- **Kế hoạch** — (1) `SearchFilters.doc_ids`: store tìm vector và đọc đoạn cho BM25/overview theo từng tệp đã chọn rồi gộp, không cần đổi SQL. (2) `NoteAskRequest.doc_ids` ở chế độ tài khoản và cục bộ, kiểm tra từng tệp thuộc note. (3) `DELETE /notes/{id}/uploads/{upload_id}`: tài khoản xóa hàng `ns_files` (đoạn tự xóa theo FK) rồi tệp trong Storage; cục bộ xóa chỉ mục `documents` theo doc_id và hàng `uploads`. (4) Frontend: ô tick mỗi tài liệu, nhớ lựa chọn theo note trong localStorage, nút xóa có hộp xác nhận. (5) Test.
- **Đã làm** — `retrieval/models.py` (`doc_ids`), `retrieval/supabase_store.py` (`_scopes`: vector tìm từng tệp rồi gộp top_k chính xác; BM25 python gom đoạn của các tệp đã chọn rồi chấm chung; BM25 RPC chế độ cục bộ gộp theo điểm, ghi `shortcut:`; `delete_note_document`). `api/models.py` (`NoteAskRequest.doc_ids`), `api/account_routes.py` (kiểm tra, lọc `documents`, route xóa: hàng `ns_files` trước, rồi Storage, lỗi Storage chỉ ghi log), `api/account_store.py` (`remove_file`), `api/app.py`, `api/note_service.py`, `api/note_store.py` (chế độ cục bộ: xóa chỉ mục trước, hàng `uploads` sau). Frontend: `api.ts` (`deleteUpload`, `ask(..., docIds)`), `NoteWorkspace.tsx` (ô tick, nhớ tệp bỏ tick theo note trong localStorage, "Chọn tất cả / Bỏ chọn tất cả", nút thùng rác và hộp xác nhận, chặn hỏi khi không tick tệp nào), `StudyIcon.tsx` (`trash`), `styles.css`.
- **Kiểm tra** — Test mới `tests/test_document_scopes.py`, `test_deleting_a_file_removes_its_row_then_its_stored_bytes`, phần mở rộng trong `test_notebook_lifecycle...`. `pytest -q` 84 passed; `tsc` và `npm run build` đạt. Chưa bấm thử trên trình duyệt (cần server khởi động lại và đăng nhập).
- **Việc tiếp theo (dừng 2026-12-07)** — Người dùng khởi động lại server và thử ô tick, nút xóa trên trình duyệt; nếu ổn thì commit và push (chưa được yêu cầu). Còn treo: lịch sử hỏi đáp vẫn giữ đoạn trích của tệp đã xóa (người dùng tạm chấp nhận); mục 6 (ghi chỉ mục một lần, cần đo bằng tệp lớn); key Gemini trong `.env` vẫn ở gói miễn phí 1000 lượt embedding/ngày, cần bật thanh toán đúng project; tải lại `WorkspaceAI_Report_Template_Cover.pdf`, `Report Socket .pdf`, `ĐC_CLC_MTH00006_HK3.2324 (1).pdf` khi có hạn mức; dòng nhắc khi trả lời thiếu tìm kiếm vector; W04/W05/W08/W13, S12; `evals/questions.yaml` chỉ khác ký tự xuống dòng.
### MCP Chrome DevTools cho Codex (2026-12-08)

- Đã đăng ký `chrome-devtools` ở cấp người dùng bằng `codex mcp add`. Codex xác nhận máy chủ đang bật. Đã thử đúng lệnh khởi chạy trong cấu hình trên Windows với Node.js v26.13.0. Máy chủ v1.15.0 cung cấp 33 công cụ và `list_pages` trả về tab `about:blank` từ Chrome. Hoàn tất.

### P-20261210-01 — Rà soát F1 (hỏi đáp có trích nguồn) theo ngôn ngữ và định dạng tệp

- **Yêu cầu** — Kiểm tra toàn bộ F1, tìm lỗi; thử .docx, .pptx, .pdf với tài liệu tiếng Anh và tiếng Việt, câu hỏi tiếng Việt, tiếng Anh, xin đổi ngôn ngữ, gõ không dấu.
- **Nghi vấn từ đọc mã** — (1) chỉ .docx được nhắc và dịch sang tiếng Việt khi nguồn tiếng Anh (`word_chunks` trong `generate_grounded_answer`); PDF, PPTX thì không. (2) Ngôn ngữ chỉ ép một chiều en→vi; câu tiếng Anh bị router gán `vi` không được sửa. (3) Câu tiếng Việt không dấu không được nhận là tiếng Việt.
- **Đang làm** — Bộ thử ở scratchpad: tạo 6 tệp (3 định dạng × 2 ngôn ngữ), chạy qua `GraphService` thật với Ollama qwen3:4b, tìm kiếm trả toàn bộ đoạn của tệp (cô lập phần ngôn ngữ).
- **Kết quả đo (2026-12-10, `scratchpad/f1/full.jsonl`, qwen3:4b)** — 31/36 đạt. Đúng ngôn ngữ và đủ dữ kiện ở mọi câu tiếng Việt/tiếng Anh thường, "Trả lời bằng tiếng Anh", tóm tắt; tài liệu tiếng Việt đạt 18/18.
  - Lỗi A: nguồn tiếng Anh + "Answer in Vietnamese" → PDF, PPTX trả tiếng Anh; DOCX đúng nhờ bước dịch riêng của Word.
  - Lỗi B: câu gõ không dấu → trả lời tiếng Việt không dấu (PDF, PPTX); với DOCX `_has_english_prose` coi câu không dấu là tiếng Anh, bước dịch không sửa được → `ExternalServiceError`, người dùng không nhận câu trả lời.
  - Lỗi C (đọc mã, đã thử regex): `_MODEL_LOCATION_REFERENCE` bỏ hẳn claim có "mục 2", "section 3", "slide 1" kể cả khi đó là nội dung tài liệu.
- **Việc tiếp theo** — Chờ người dùng đồng ý sửa: A áp bước nhắc + dịch cho mọi định dạng; B thêm quy tắc viết tiếng Việt có dấu và không làm hỏng cả câu khi dịch thất bại; C chỉ bỏ claim khi vị trí đó không có trong đoạn được trích.
- **Đo trên tệp thật (2026-12-10, `scratchpad/f1/run_real.py`, `real_ollama.jsonl`)** — `2026_Project_Virtual_Assistant_Academic.pdf` (8 trang, 22 đoạn) và `CT_Week3_Decomposition_v2 (1).pptx` (18 slide, 27 đoạn); tìm kiếm thật (Gemini embedding + BM25 + RRF, không rerank như app), qwen3:4b. 17/17 trích đúng trang/slide, đúng ngôn ngữ chính, P7 từ chối đúng. Lỗi A xác nhận nặng ở tóm tắt: "Tóm tắt tài liệu" 5/14 ý tiếng Anh, "Tóm tắt các slide" 6/14 ý tiếng Anh (tiêu đề tiếng Việt, nội dung chép nguyên văn). Lỗi nhỏ: S3 bỏ sót "Waitlist" và dịch prerequisite thành "tiền đề"; P5 dịch clarification thành "giải thích".
- **Đã sửa (2026-12-10)** — `graph/builder.py`: bước dịch áp cho mọi đoạn không phải tiếng Việt (trước chỉ .docx); dịch song song, dịch thất bại hoặc ra tiếng Việt không dấu thì giữ câu gốc thay vì lỗi cả câu; `_has_english_prose` nhận câu ngắn có ≥3 từ thường ("A booking lasts at most 3 hours"); câu nhắc tiếng Việt chỉ thêm cho tóm tắt và .docx (thêm cho câu hỏi PDF làm qwen3:4b bịa "10/10/2026" ở P7 5/5 lần, code cũ từ chối 3/3), có thêm "không đoán" và ghi thuật ngữ tiếng Anh trong ngoặc. `graph/citations.py`: chỉ bỏ claim có "trang/mục/page/section/slide N" khi đoạn được trích không có đơn vị nào kèm số N. Test mới (thất bại trên code cũ): `test_a_location_is_kept_only_when_the_cited_text_has_it`, `test_a_failed_translation_keeps_the_grounded_answer`, `test_short_english_clauses_are_found_for_translation`; sửa `test_english_source_answer_...` (PDF tiếng Anh nay được dịch). `pytest -q` 125 passed.
- **Đo lại** — Bộ tự tạo 36/36 đúng ngôn ngữ và dữ kiện (trước 31/36). Tệp thật với Gemini embedding: tóm tắt P6 0/14 ý tiếng Anh, S6 0/16 (trước 5/14, 6/14); S3 đủ 7 bài toán con, "môn tiên quyết"; P7 từ chối đúng 2/2. Sau đó hết hạn mức Gemini embedding trong ngày → đo cũ/mới chỉ BM25 (`real_old_bm25`, `real_new_bm25`): tóm tắt cũ 5/12 và 6/13 ý tiếng Anh, mới 0/12 và 0/9; các câu khác như nhau.
- **Còn lại** — P7 khi chỉ có BM25 (không vector): cả code cũ lẫn mới bịa "10/10/2026" từ trang 7 — lỗi bịa có từ trước, phụ thuộc đoạn trích; chưa sửa. P5 vẫn dịch clarification thành "giải thích". Một lần S1 mất 133 s (Ollama chậm bất thường). Chưa commit.
- **Mục 1 và 2 (2026-12-10)** — `graph/citations.py` `_unsupported_figure`: bỏ claim có ngày (10/10/2026, 2026-10-10, "ngày 15 tháng 9", "October 10", "10 Oct") hoặc số đứng riêng mà đoạn được trích không nêu; chuẩn hóa "2,000"="2.000", "03"="3", số viết bằng chữ ("three", "ba") và ngày/tháng của ngày trong nguồn; bỏ qua số trong nhãn (R5, G2.2, C1, CSC10014), số đầu dòng liệt kê, "5-7" không tính là ngày. `graph/builder.py` `vector_search`: khi embedding lỗi (hết hạn mức) trả `coverage_note` "Lượt này chỉ tìm theo từ khóa…" (giao diện đã hiện sẵn ở `AnswerContent.tsx`). Sửa dữ liệu giả trong test có số bịa ("Ý từ đoạn D{index}", "cách viết V{page}"). Test mới thất bại khi tắt tính năng: `test_a_date_or_number_is_kept_only_when_the_cited_text_states_it` (10 ca), `test_keyword_only_answers_say_semantic_search_was_unavailable`. `pytest -q` 137 passed.
- **Đo** — Chỉ BM25: P7 từ chối đúng (ý "10/10/2026" bị loại; trước bịa ở cả code cũ). Lần đầu loại nhầm "CSC10014" thành số 14 → sửa regex (không cho chữ số đứng sát), thêm ca test. Khóa Gemini mới (người dùng cập nhật) chạy được: tệp thật với Gemini 17/17 trích đúng trang, P7 từ chối, 0 ý bị loại nhầm; bộ tự tạo 36/36. Còn: S3 lần này lại thiếu Waitlist và dịch "tiền đề" (dao động của qwen3:4b, câu trả lời viết thẳng tiếng Việt nên không qua bước dịch). Chưa commit.
- **Quyết định (2026-12-10)** — Người dùng giữ nguyên cách tìm kiếm hiện tại (Gemini embedding + BM25 + RRF); không thêm embedding dự phòng trên máy. Các sửa F1 ở trên vẫn chưa commit.

### P-20261210-02 — Nâng cấp: thanh chức năng, lỗi tồn đọng a/b, đánh giá gửi mail tự động

- **Yêu cầu** — Nâng cấp tối ưu và chất lượng; đưa các chức năng lên thanh tác vụ, bấm là chuyển tới; cho ý kiến về chức năng tự tạo và gửi mail theo WorkSpaceAI.
- **Đã làm** — `frontend/src/AppNav.tsx` (mới): `parseRoute`/`routeKey`/`noteHref`, thanh Trang chủ · Sổ tay · Hộp thư (`aria-current`; trong một note thì "Sổ tay" sáng — người dùng 2026-12-11 bỏ Hỏi đáp và Ôn tập khỏi thanh). Tab Hỏi đáp/Ôn tập trong note là liên kết; CSS `.view-tabs a` (trước nhắm `button` nên mất kiểu dáng khi đổi sang liên kết). Địa chỉ mới `#notes`, `#note/<id>/study`; `App.tsx` định tuyến theo `Route`, đổi Hỏi đáp↔Ôn tập cùng note không dựng lại trang; tab trong `NoteWorkspace` thành liên kết (prop `view`). Thanh có ở Landing (đã đăng nhập), note, hộp thư, trang `#notes`; CSS trong `styles.css`, `landing.css` (xuống dòng ≤900 px, biểu tượng trên chữ ≤560 px). Bỏ `.back-to-notes`.
  - Lỗi a: bỏ `_parse_datetime` (`retrieval/supabase_store.py`), Pydantic đọc mốc ".12345+00:00"; test `test_postgres_timestamps_with_five_fraction_digits_are_read`.
  - Lỗi b: `sql/008_delete_account_cascade.sql` — `touch_parent` bỏ cập nhật note khi xóa dây chuyền (`pg_trigger_depth() > 1`). Người dùng cần chạy trong SQL Editor; chưa thử trên Supabase.
- **Kiểm tra** — `pytest -q` 138 passed; `tsc`, `npm run build` đạt; xem thử thanh ở 1440 px và 390 px (trang xem thử tạm, đã xóa). Chưa bấm thử luồng đăng nhập thật.
- **WorkSpaceAI (đọc 2026-12-10)** — Không có LICENSE → không chép mã, chỉ học thiết kế. F3: sinh nháp (Ollama/Gemini, JSON subject/body, không tự đặt ngày), duyệt bắt buộc + băm SHA-256 nội dung, gửi qua Gmail API `gmail.send` hoặc SMTP, trạng thái DRAFT→APPROVED→SENDING→SENT/FAILED/DELIVERY_UNKNOWN, không có hẹn giờ tự gửi.
- **Việc tiếp theo** — Đã làm gửi mail ở P-20261211-01. Chưa commit.

### P-20261211-01 — Soạn và gửi thư: AI soạn nháp → người dùng duyệt → gửi

- **Yêu cầu** — Người dùng (contributor WorkSpaceAI) yêu cầu làm chức năng tạo và gửi mail theo thiết kế F3 của WorkSpaceAI, cho hệ thống hiện tại.
- **Đã làm**
  - `sql/009_mail_send.sql` (mới): `ns_mail_accounts.can_send`; bảng `ns_mail_drafts` (trạng thái draft/approved/sending/sent/failed/unknown, `digest`, RLS `own_rows`, trigger `touch_row`).
  - `prompts/mail_compose.md` + `graph/mail.py::compose_mail`: thư gốc bọc `<untrusted_mail>`; không bịa ngày, tên, mã, mà để `[chỗ trống]`; `warnings` = ngày/số AI viết mà yêu cầu và thư gốc không có (`missing_figures`).
  - `api/mail_routes.py`: quyền `gmail.send` là tuỳ chọn (`can_send`); `POST/PATCH/DELETE /mail/drafts`, `/approve` (cần `confirm`, không còn `[...]`, khóa theo `updated_at`), `/send`.
    - Người nhận mặc định là người gửi thư gốc, không lấy từ AI.
    - Kiểm SHA-256 so với bản đã duyệt và bản client giữ.
    - Chiếm quyền gửi bằng PATCH có điều kiện approved→sending.
    - 5xx hoặc mất mạng thì `unknown`, không gửi lại. 401/403 thì `failed` và `can_send=false`. Giới hạn 20 thư/24 giờ.
  - Frontend:
    - `mail/MailDrafts.tsx` (mới): khung soạn; thẻ nháp sửa được; ô "Tôi đã đọc lại" để duyệt; xem bản khóa; hộp xác nhận gửi; nhãn trạng thái; nút "Cấp quyền gửi".
    - Nút "Soạn trả lời" trên từng thư (`MailList`).
    - `api.ts` thêm kiểu và lời gọi; đổi câu quyền riêng tư trong `MailConnect`.
- **Kiểm tra**
  - `pytest -q` 144 passed. `tests/test_mail_send.py` gồm 6 test: trả lời đúng người gửi; sửa sau khi duyệt thì mất duyệt; 503→unknown và 403→failed, không gửi lại; cần quyền gửi và điền chỗ trống; cảnh báo ngày AI tự thêm.
  - `tsc` và `npm run build` đạt.
  - Xem thử các trạng thái bằng dữ liệu giả ở 1440 px và 390 px (trang xem thử tạm, đã xóa). Kết quả: nút Duyệt bị khóa khi còn `[Họ và tên]`; nút Gửi bị khóa khi chưa có quyền; "Soạn trả lời" đặt con trỏ vào ô yêu cầu.
- **Việc tiếp theo**
  - Người dùng chạy `sql/008` và `sql/009` trong SQL Editor.
  - Thêm scope `https://www.googleapis.com/auth/gmail.send` ở Google Cloud (OAuth consent → Data access), rồi bấm "Cấp quyền gửi" để kết nối lại.
  - Chưa thử gửi thật. Chưa commit.

### P-20261211-02 — Hộp thư: hai thẻ, nội dung thư đúng ý, gửi kèm tệp

- **Yêu cầu**
  - Tách "Quản lý thư" và "Soạn thư" thành hai thẻ trong Hộp thư.
  - Sửa lỗi: yêu cầu "Xin sục" bị AI chép vào tiêu đề kèm "Re:", thân thư viết chung chung và ký tên bịa "Sục vương".
  - Thêm chức năng gửi kèm tệp.
- **Đã làm**
  - Thẻ: `#mail` (Quản lý thư) và `#mail/compose` (Soạn thư).
    - `Route` của mail có thêm `view`; `routeKey` thêm `mail/<view>`.
    - Đổi thẻ không dựng lại trang (`App.tsx`).
    - "Soạn trả lời" chuyển sang thẻ Soạn thư và đặt con trỏ vào ô nội dung.
    - Thẻ Soạn thư hiện số thư chờ duyệt hoặc chờ gửi.
  - Nội dung:
    - `prompts/mail_compose.md`: yêu cầu là nội dung cần nói, thân thư phải giữ mọi ý; tiêu đề là tóm tắt khoảng 10 chữ; thư mới không có "Re:"; chữ ký là `[Họ và tên]` và `[Mã số sinh viên]`.
    - `compose_mail` bỏ "Re:/Fwd:" ở thư mới; `_signed_by_student` thay tên ký mà yêu cầu không nêu bằng chỗ trống.
    - Ô nhập đổi tên thành "Nội dung muốn gửi" và có dòng hướng dẫn.
  - Tệp đính kèm:
    - `sql/010_mail_attachments.sql`: bảng `ns_mail_attachments` lưu tệp dạng bytea; khóa ngoại kép `(draft_id, user_id)`; xóa theo nháp hoặc tài khoản; RLS.
    - Route `POST /mail/drafts/{id}/attachments` và `DELETE …/attachments/{file_id}`. Tối đa 5 tệp, tổng 10 MB; chặn loại tệp Gmail cấm (.exe…). Thay đổi tệp làm mất trạng thái duyệt.
    - `draft_digest` gồm tên và SHA-256 của tệp; nháp không có tệp giữ nguyên digest cũ.
    - Khi gửi, băm lại nội dung tệp đã lưu.
    - Gửi qua `upload/gmail/v1/.../messages/send?uploadType=multipart` (nhận tới 35 MB).
    - Frontend: chọn tệp khi soạn (tải lên sau khi tạo nháp) và trong thẻ nháp; tên tệp được đưa cho AI để nhắc trong thư.
- **Kiểm tra**
  - `pytest -q` 146 passed, gồm test thư mới không "Re:" và thay chữ ký bịa, và test tệp: chặn .exe, thêm tệp sau khi duyệt thì mất duyệt, đổi bytes thì 409, MIME có đúng tệp.
  - `tsc` và `build` đạt.
  - Thử thật với qwen3:4b: thư giữ đủ ý, tiêu đề tóm tắt, chữ ký để chỗ trống. Gemini đang lỗi 503 nên chưa thử được.
  - Chưa xem giao diện hai thẻ và ô tệp trên trình duyệt.
- **Việc tiếp theo** — Người dùng chạy `sql/010_mail_attachments.sql`. Chưa commit.

### P-20261211-03 — Trang trắng ở thẻ Soạn thư; lịch sử thư bên phải, thu gọn

- **Nguyên nhân trang trắng** — Máy chủ `api.main` của người dùng chạy từ 00:16, trước khi có tệp đính kèm, nên trả về thư nháp không có `attachments`. Giao diện đọc `draft.attachments.length` thì lỗi khi hiển thị và trang trắng (chỉ thẻ Soạn thư hiển thị nháp).
- **Đã làm**
  - `api.ts`: `withFiles` coi trường `attachments` thiếu là rỗng, cho mọi lời gọi trả về nháp.
  - `ErrorBoundary.tsx` (mới) bọc ứng dụng trong `main.tsx`: lỗi khi hiển thị thì hiện thông báo và nút tải lại.
  - Thẻ Soạn thư chia hai cột (`.mail-compose-layout`; xếp chồng khi ≤960 px). Trái: khung soạn. Phải: "Thư đã soạn" gồm các dòng thu gọn (trạng thái, tiêu đề, giờ; `aria-expanded`). Bấm một dòng thì thư đó mở bên dưới, mỗi lần chỉ mở một thư; thư vừa soạn tự mở.
- **Kiểm tra** — `pytest -q` 146 passed; `tsc` và `build` đạt. Xem thử ở 1440 px và 390 px với một nháp thiếu `attachments`: không lỗi, mở và đóng đúng, không tràn khung. Trang xem thử đã xóa.
- **Việc tiếp theo** — Người dùng khởi động lại `api.main` và chạy `sql/010`. Chưa commit.

### P-20261211-04 — Công thức toán trong tệp và câu trả lời

- **Lỗi tìm được (kiểm bằng tệp có công thức thật)**
  - Word: python-docx bỏ qua công thức OMML (`m:oMath`). "Nghiệm là [công thức] với a khác 0" chỉ còn "Nghiệm là  với a khác 0"; công thức đứng riêng một dòng mất hẳn.
  - PowerPoint: ô chữ có công thức được lưu trong `mc:AlternateContent`, mà python-pptx bỏ qua, nên mất cả ô (cả chữ thường lẫn công thức).
  - Câu trả lời in LaTeX dưới dạng chữ thô.
  - Mô hình viết `\sqrt` hoặc `\sum` trong JSON (thoát không hợp lệ) thì cả câu trả lời lỗi; `\frac` và `\theta` bị đọc thành ký tự điều khiển.
- **Đã làm**
  - `ingest/math_text.py` (mới): OMML → LaTeX cho các phần tử f, sSup/sSub/sSubSup/sPre, rad, nary, d, func, limLow/limUpp, acc, bar, groupChr, eqArr, m. Công thức trong câu thành `$…$`, công thức riêng dòng thành `$$…$$`. Chữ font toán (𝑥, 𝐴, ℎ) trong PDF đọc thành chữ thường.
  - `document_extractor.py`: Word đọc đoạn có công thức theo đúng thứ tự; PowerPoint đọc cả hình trong `mc:Choice` và ô chữ, bảng, ghi chú có công thức.
  - `adaptive_chunker.py`: phần `$…$` không bị coi là cột bảng hay mã.
  - `retrieval/structured_json.py`: nhân đôi dấu `\` của LaTeX trước khi đọc JSON, dùng cho cả Gemini và Ollama.
  - `builder.py`: bước kiểm tiếng Anh bỏ qua công thức; bước dịch giữ nguyên công thức. `citations.py`: `$1/2$` không bị coi là ngày.
  - Prompt rag_answer, direct_answer, quiz, flashcards, mindmap: chép công thức đúng ký tự, dạng LaTeX.
  - Frontend: `MathText.tsx` và `MathMarkdown.tsx` (KaTeX, remark-math, rehype-katex). KaTeX chỉ tải khi văn bản có công thức; bundle chính +7 KB. Áp dụng cho câu trả lời, nguồn trích, quiz, thẻ ghi nhớ và mind map.
- **Kiểm tra**
  - `pytest -q` 154 passed (`tests/test_math.py` có 8 test).
  - Thử thật với qwen3:4b trên Word có công thức: cả 3 câu giữ đúng công thức. Gemini lỗi 503 nên chưa thử.
  - Xem thử KaTeX ở 1000 px: phân số, căn, tổng, giới hạn và ma trận đúng; công thức lỗi hiện mã đỏ, trang không hỏng.
  - `npm audit`: 4 cảnh báo mức thấp của KaTeX (chỉ khi đã bị prototype pollution và bật `trust`; ta để `trust` tắt).
- **Việc tiếp theo** — Tệp đã tải lên trước đây cần tải lại để được đọc công thức. PDF tạo từ LaTeX vẫn mất chỉ số trên và dưới (giới hạn của pypdf). Chưa commit.

### P-20261211-05 — Dựng lại công thức trong PDF tạo từ LaTeX (Beamer, pdfTeX)

- **Lỗi** — Câu trả lời trên Chuong 1.pdf và Chuong 2.pdf vẫn hiện "x2 + y2", "lim (x,y)→(a,b)" tách dòng, "Σ_{i=1}^m" và "∫∫_D" dạng chữ thô. Nguyên nhân: pypdf đọc chỉ số trên và dưới như chữ thường cùng dòng.
- **Quy tắc chuyển sang LaTeX**
  - Word và PowerPoint: đọc phần tử công thức OMML (P-20261211-04).
  - PDF (`ingest/pdf_math.py`, mới): đọc từng mảnh chữ kèm vị trí, cỡ và font của pypdf.
    - Font toán của TeX (CMMI, CMSY, CMEX, MSBM, …) là công thức. CMR và CMBX chỉ tính khi đứng cạnh công thức. Font chữ Việt (VNSS) là văn bản.
    - Mảnh nhỏ hơn 0,85 cỡ chữ chính, nằm cao hơn thì thành `^{}`, thấp hơn thì thành `_{}`.
    - ∑ ∏ ∫ ∬ (font CMEX) nhận cận trên và cận dưới theo vị trí; ∫∫ thành `\iint`. lim, sin, ln, … thành `\lim`, `\sin`, `\ln`.
    - MSBM thành `\mathbb{}`. Ký tự vùng riêng (ngoặc lớn U+F8F1–F8F3) bị bỏ.
    - Mảnh ghép không khớp chữ pypdf, hoặc trang không có font toán: giữ nguyên chữ cũ.
  - Câu trả lời của mô hình: prompt yêu cầu `$…$`. Nếu mô hình vẫn viết LaTeX trần ("lim_{…}", "Σ_{i=1}^m"), `frontend/src/looseMath.ts` tự bọc `$…$`. Không áp dụng cho dòng đã có `$`, dòng có mã, tên kiểu snake_case và chữ tiếng Việt.
- **Kiểm tra**
  - Cả 148 trang của hai tệp: 1050/1050 công thức KaTeX vẽ được. Kiểm bằng mắt Chuong 1 trang 29, 31, 57 và Chuong 2 trang 4, 7, 12.
  - `pytest -q` 159 passed (thêm 5 test cho `pdf_math`). `tsc` và `npm run build` đều qua.
  - Thử `wrapLooseMath` với 12 câu: lim, Σ, ∫∫_D, `$` có sẵn, phần trăm, snake_case, danh sách Markdown và khối mã.
- **Giới hạn** — Phân số hiển thị (tử số trên mẫu số cùng cỡ chữ, như ∂z/∂s ở Chuong 1 trang 88) chưa dựng lại được; chúng vẫn hiện thành "∂z ∂s". Chưa thử PDF tạo bằng công cụ khác (Word xuất PDF, máy quét).
- **Sửa thêm: chỉ số dính sát, phân số đè lên nhau**
  - Nguyên nhân chính: CSS là của KaTeX 0.19 (lớp `katex-sizing`), còn rehype-katex sinh HTML bằng KaTeX 0.16 riêng của nó (lớp `sizing`). Vì vậy chỉ số và tử/mẫu số có cỡ bằng chữ chính và đè lên gạch phân số. Đã hạ `katex` xuống `^0.16.47` để chỉ còn một bản.
  - Mô hình hay chép `x_{0}` thành `x0`: trong công thức, một chữ thường đứng ngay trước số 0 được đưa thành chỉ số dưới (`MathMarkdown.tsx`, `withIndexZero`). x1, x2 giữ nguyên vì có thể là chỉ số hoặc bình phương trong dữ liệu cũ.
  - `styles.css`: công thức cỡ 1.08em; dòng có phân số có thêm khoảng trên dưới, hai bên phân số có thêm khoảng nhỏ.
  - Đã xem bằng mắt các câu trong ảnh của người dùng (đạo hàm riêng, hàm tuyến tính hóa, đạo hàm theo hướng, hàm ẩn): hiển thị đúng. `tsc` và `npm run build` qua. `npm audit` vẫn báo cảnh báo KaTeX mức thấp (chỉ khi bật `trust`; ta để tắt).
- **Việc tiếp theo** — Tải lại Chuong 1.pdf và Chuong 2.pdf, rồi khởi động lại `api.main`. Chưa commit.

### P-20261211-06 — Soạn thư bằng AI: đầy đủ, đúng người gửi, dựa trên thư liên quan

- **Yêu cầu** — Kiểm tra hệ thống, tối ưu chức năng; thư AI soạn phải đầy đủ, thông minh, bao quát.
- **Đã làm**
  - Thông tin người gửi (họ tên, MSSV, lớp):
    - Ô "Người gửi" thu gọn trong form soạn. Lưu vào `user_metadata.mail_sender` của Supabase Auth (theo tài khoản, không cần SQL mới). Tên lúc đăng ký được điền sẵn.
    - Gửi kèm khi soạn (`DraftCreate.sender`, `StudentProfile`).
    - Mô hình luôn viết `[Họ và tên]`, `[Lớp]`, `[Mã số sinh viên]`; máy chủ điền giá trị thật (`_filled`) và ký bằng hồ sơ (`_signature`). Lý do: qwen3:4b từng chép sai MSSV (22120145 thay vì 22120345).
  - Thư liên quan (`related_mails`, chỉ cho thư mới):
    - Lấy tối đa 2 thư đã lưu cùng việc. Chỉ tính các từ hiếm trong hộp thư, bỏ qua số, và cần ít nhất 2 từ trùng.
    - Đưa vào prompt dưới dạng môn, tóm tắt và việc kèm hạn, bọc là dữ liệu không tin cậy.
    - Ngày lấy từ thư liên quan vẫn hiện cảnh báo để sinh viên kiểm tra.
  - Kiểm tra đủ ý: nếu nháp thiếu ngày hoặc số của yêu cầu, hoặc không nhắc tệp đính kèm nào, AI viết lại một lần và được chỉ rõ chi tiết còn thiếu. Bản nào thiếu ít hơn thì được giữ.
  - `prompts/mail_compose.md` viết lại:
    - đủ ý là ưu tiên số một;
    - cách xưng hô theo người nhận: thầy/cô, phòng ban, bạn bè;
    - khi trả lời thì đáp từng câu hỏi của thư gốc;
    - bố cục từng đoạn, dài 80–250 chữ;
    - tiêu đề có môn học và tên;
    - một ví dụ mẫu.
  - Tiêu đề không còn đuôi "- [Họ và tên]" khi chưa có tên. Câu cảnh báo ngày và số viết lại cho đúng với thư liên quan.
- **Kiểm tra**
  - `pytest -q` 163 passed. Thêm 4 test: hồ sơ điền chỗ trống và chữ ký; nháp thiếu chi tiết thì viết lại; thư liên quan cần từ hiếm; thư liên quan là dữ liệu và ngày của nó vẫn được cảnh báo.
  - `tsc` và `npm run build` đạt. Xem thử form ở 1280 px (trang tạm, đã xóa).
  - Thử thật 4 tình huống (thư mới có thư liên quan, trả lời thư cô, yêu cầu ngắn "Xin bảng điểm", thư gửi phòng đào tạo):
    - qwen3:4b chạy 2 lần: thư đủ ý, đúng MSSV, có tên tệp và lời cảm ơn, không cảnh báo sai, 1–3 giây mỗi thư.
    - Gemini: thư đủ ý, xưng "thầy Hùng" nhờ thư liên quan.
  - Supabase advisors: không có vấn đề mới.
    - INFO: khóa ngoại chưa có chỉ mục ở `ns_mail_attachments` và `ns_mail_drafts.reply_to`; bảng nhỏ nên chưa cần.
    - INFO: bảng cũ `documents` và `document_chunks` bật RLS nhưng không có policy.
    - WARN: chưa bật Leaked Password Protection trong Auth.
- **Việc tiếp theo** — Khởi động lại `api.main`, điền "Người gửi" một lần. Có thể làm thêm nút "AI sửa theo góp ý" trên bản nháp. Chưa commit.


## Quiz theo khái niệm (2026-12-12)

- **Trạng thái** — Xong bước 1–3, chưa commit. Chưa làm bước 4 (kiểm tra đáp án bằng mô hình).
- **Đã làm**
  - `graph/study.py`: quiz rút khái niệm theo từng phần của tệp (`_find_concepts`), gộp và xếp hạng bằng code (`_pick_concepts`), rồi mỗi khái niệm một câu hỏi từ chunk gốc cùng chunk trùng từ (`_support`) và tên các khái niệm khác làm gợi ý đáp án nhiễu (`_quiz`). Flashcard và mindmap giữ nguyên đường cũ.
  - `prompts/study_concepts.md` (mới), `prompts/study_quiz.md` viết lại cho một khái niệm. `SYSTEM_FLOWS.md` mục 4 đã cập nhật.
  - `tests/test_study.py`: `Chat` giả trả khái niệm theo schema; thêm test quiz theo khái niệm.
- **Kiểm tra** — `pytest -q` 204 passed. Chưa thử với qwen3:4b và tài liệu thật.
- **Việc tiếp theo** — Thử trên tài liệu thật, đo thời gian (số lần gọi tăng). Thêm budget cho model 9B và bước kiểm tra `evidence`/verify nếu còn câu sai. Nếu quiz bị chậm, cho UI chọn chế độ nhanh.

- **Cập nhật (cùng ngày)** — Flashcard và mindmap cũng đi theo khái niệm: `_guided` rút khái niệm từng tệp, chunk của khái niệm là nguồn, prompt nhận `<concepts>` (`study_flashcards.md` mục 6, `study_mindmap.md` mục 7). Tệp không rút được khái niệm thì dùng chunk rải đều như trước. `pytest -q` 205 passed. Chưa đụng tới hỏi đáp (`/ask`).

## Kế hoạch khắc phục theo đánh giá ngoài (2026-12-12)

- **Nguồn** — `Downloads/nh_gi_v_gi_i_ph_p_kh_c_ph_c_n_notestudy.md`, đã đối chiếu với mã. Trạng thái: mới lập kế hoạch, chưa làm.
- **Đã kiểm với mã** — Đúng: lịch sử lọc theo `provider` (`api/account_routes.py:277`); `temperature=0` ở cả Gemini và Ollama nên "Tạo lại" ra bài giống nhau; không có streaming (`ollama_client.py` `stream: False`); không có `doc_lang`, không có OCR; `coverage_note` tính trước khi chạy lô (`read_overview`); điều kiện gộp `english_query` dựa vào đa số đoạn tìm được (`fuse_candidates`); tác vụ nền chạy bằng `BackgroundTasks`; `is_heading_only` chỉ gom chunk toàn đề mục, chưa có `chunk_type='toc'`. Đã có sẵn (báo cáo thiếu): tách câu hỏi nhiều chủ đề (`sub_questions` trong router).
- **Thứ tự** — P1 đo lường nền; P2 truy xuất (TOC, cross-lingual, coverage_note); P3 quiz/tóm tắt theo khái niệm (quiz, flashcard, mindmap đã xong); P4 lịch sử không theo provider, temperature khi tạo lại; P5 streaming; P6 hàng đợi, OCR, hộp thư.
- **P1 (2026-12-12), làm dở** — Xong: tách chỉ số truy xuất khỏi chấm câu trả lời. `graph/service.py` trả thêm `context_pages` (đoạn đưa vào mô hình) và `candidate_pages` (đoạn sau rerank); `evals/run_eval.py` có `retrieval_metrics` (Recall và MRR theo `pages` của câu hỏi, cho cả context và candidates), `summarize` in thêm hai số đó và chia các câu search hỏng thành "không tìm đúng trang" hay "tìm đúng mà trả lời sai". `pytest -q` 206 passed.
  - Chưa làm: chạy baseline mới (Ollama chưa chạy lúc đó; Gemini tốn quota nên chờ xác nhận); LLM-as-a-Judge (faithfulness, completeness, citation); bộ mẫu cho quiz và tóm tắt; mở rộng thêm tài liệu. Bản chạy cũ trong `H:/NoteStudy_diag/eval_*.jsonl` không có `context_pages` nên không tính được Recall/MRR, cần chạy lại.
- **Baseline Ollama (2026-12-12)** — `H:/NoteStudy_diag/eval_baseline_1212.jsonl`, qwen3:4b, 35 câu, 1 lượt, dump chunk cũ ngày 6/12: pass 31/35, ý đạt 89%, trung vị 4,8 s (chậm nhất W17 75 s, W13 36 s, S16 32 s). Truy xuất (30 lượt search): Recall context 94%, MRR 0,79; Recall candidates 100%. 4 câu hỏng: S12 (câu nhiều ý, thiếu trang trong context → truy xuất), W03, W08, W13 (đủ trang mà vẫn thiếu chi tiết → sinh câu trả lời). 6/16 lượt hỏi tài liệu WorkspaceAI có trang 2–4 (mục lục, danh mục hình, bảng) trong context.
- **P2a (2026-12-12)** — `ingest/adaptive_chunker.py`: `is_contents_page_chunk` nhận ra chunk mục lục dạng "tiêu đề | số trang", dấu chấm dẫn, hoặc toàn đề mục (≥3 dòng, ≥80% dòng kết thúc bằng số trang); `graph/builder.py` `select_context` loại chúng khỏi hỏi đáp, còn tóm tắt/mindmap/ôn tập vẫn đọc qua `corpus_reader`. Chọn lọc lúc truy vấn thay vì thêm cột `chunk_type` lúc nạp: không cần migration hay nạp lại tài liệu cũ, hiệu quả như nhau. Quét 4 dump: bắt đúng 5 chunk mục lục mới, không bắt nhầm chunk nội dung. `pytest -q` 207 passed. Chạy lại câu W: `eval_p2a.jsonl`.
- **Phát hiện chưa sửa** — `is_heading_only` coi cả câu thân bài một dòng bắt đầu bằng số ("4. Publish the usable result. A requested count is a target...,") là đề mục và loại khỏi context: mất nội dung thật (thấy ở trang 11 và 25 của dump WorkspaceAI).
- **Lưu kết quả eval** — `reports/eval-history/` có `eval_baseline_1212.jsonl`, `eval_p2a.jsonl` và `README.md` (bảng tổng kết, dữ liệu dùng, ghi chú). Bản gốc vẫn ở `H:/NoteStudy_diag/`.
- **B1–B2 (2026-12-12)** — `is_heading_only` không còn coi câu đánh số là đề mục (`ingest/adaptive_chunker.py`); `select_context` nới top-k cho câu nhiều chủ đề: +2 đoạn mỗi chủ đề thêm, tối đa 12 (`_context_limit`). Câu S: pass 17/18 không đổi, S12 Recall context 0,5→1,0. Lịch sử: `reports/test-history` (208 và 209 test), `reports/eval-history/eval_b2_topk.jsonl`.
- **B3–B5 (2026-12-12)** — B3 (P2b `doc_lang`) bỏ qua: baseline không có lỗi truy vấn chéo ngôn ngữ (Recall candidates 100%). B4: `coverage_note` của tóm tắt nêu số lô không đọc được (`generate_grounded_answer`). B5 (P4): `/ask` đọc lịch sử không lọc provider; `/study` đọc 2 bài gần nhất cùng loại và truyền `avoid` vào bước rút khái niệm (quiz, flashcard; mindmap không) để "Tạo lại" ra nội dung khác; chưa có test cho phần route này. **B2 đã hoàn tác** vì làm W05 hỏng (router tách truy vấn phụ cho câu một chủ đề). Lịch sử: `reports/test-history` (211 test), `reports/eval-history/eval_after_b5.jsonl` (W17 lỗi do Ollama tắt).
- **Việc tiếp theo** — Bật lại Ollama, chạy lại 35 câu để xác nhận W05 hồi phục và đo W17; P3 (tóm tắt theo khái niệm); P5 streaming cần sửa `NoteWorkspace.tsx` (đang có thay đổi chưa commit) nên chờ bạn đồng ý.
- **Tách prompt theo provider và quote-then-answer cho qwen3:4b (2026-12-12)** — `prompts/loader.py` (`load_prompt(name, profile)`, `has_profile_prompt`), `retrieval/ollama_client.py` (`prompt_profile = "ollama"`), `graph/state.py` (`QuotedClaim`, `QuotedAnswerPayload`), `graph/builder.py` (`_from_quoted`; chỉ hỏi đáp dạng search, tóm tắt giữ prompt chung), `prompts/rag_answer.ollama.md` (bản chung đổi luật 3, thêm một ý mỗi phần hỏi). Gemini không đổi. `pytest -q` 214 passed. **Chưa eval** vì Ollama tắt: cần chạy 35 câu với Ollama (so với baseline 31/35) và vài câu Gemini để xác nhận không đổi; nếu Ollama kém đi thì xóa `rag_answer.ollama.md` là quay về như cũ.
- **Eval quote-then-answer (2026-12-12)** — `reports/eval-history/eval_quote.jsonl`: 27/35 (baseline 31/35), S15 bịa thay vì từ chối. Đã gỡ prompt `rag_answer.ollama.md`, `QuotedAnswerPayload`, `_from_quoted`. Giữ `load_prompt(name, profile)`; `graph/builder.py` truyền `prompt_profile` của chat provider cho các prompt trả lời và của router provider cho router/rewrite; chưa provider nào có bản riêng. Mã hiện tại: `eval_current_1212.jsonl` 31/35, ý đạt 90%, câu hỏng như baseline; W05 hồi phục. `pytest -q` 213 passed.
- **Note chỉ trả lời từ tài liệu (2026-12-12)** — `graph/builder.py`: `_is_small_talk` (gấp dấu, ≤12 từ) và trong `route_query`, khi có tài liệu/tệp đang chọn mà router chọn `direct` cho câu không phải xã giao thì chuyển sang `pdf`/`search` (`reason` thêm `direct_overridden_in_notebook`). `prompts/direct_answer.md` cấm mô tả cấu trúc bên trong NoteStudy. Sửa prompt router đã thử và hoàn tác vì làm W05, W09 hỏng. Eval Ollama 33/37 (thêm S19, S20), Gemini S18–S20 đạt. `pytest -q` 224 passed.
- **Tóm tắt nhiều tệp mất Chuong 2 / "không tìm thấy tệp" (2026-12-12)** — Nguyên nhân: bước viết lại chép tên tệp từ trích dẫn trong lịch sử. `graph/builder.py`: `_without_sources` lọc trích dẫn, tiêu đề theo tệp và mục Nguồn khỏi lịch sử; `apply_metadata_filter` gọi `resolve_document(..., strict=False)` cho câu đã viết lại; `_VI_DOCUMENT_SUMMARY` nhận "những ý chính có trên file/tệp". `graph/document_scope.py`: tham số `strict`. Test tái hiện cả hai lỗi. `pytest -q` 231 passed; eval Ollama 33/37 như trước.
- **Tổng quan kiến trúc theo luồng (2026-12-12)** — Thêm `ARCHITECTURE.md`: sơ đồ mermaid và bảng kỹ thuật cho kiến trúc tổng thể, lập chỉ mục, hỏi đáp Hybrid RAG, tóm tắt map-reduce, ôn tập theo khái niệm, thư Gmail, kiểm thử/eval. `SYSTEM_FLOWS.md`: cập nhật ngày, regex tóm tắt, lịch sử bỏ tên tệp, `strict=False`, lọc trang mục lục, bước dịch cho mọi định dạng, lưu hỏi đáp lỗi trả `id=0`, `coverage_note` sau lô, danh sách `avoid`. Chỉ sửa tài liệu, không đổi mã.

## Báo cáo cuối kỳ môn Tư duy tính toán (2026-12-13)

- **Yêu cầu** — Báo cáo tổng quan ≤ 20 trang, trọng tâm Implementation và Evaluation/Testing, minh chứng test ở phụ lục; sửa theo góp ý của thầy (input/output và thời gian phản hồi ở mục tiêu, FR/NFR theo feature, provider, vector/BM25, sơ đồ thành phần + luồng có xác thực, agent và lưu trữ, ngưỡng điểm, chồng lấn 150/50 ký tự).
- **Đã làm** — `reports/final-report/NoteStudy_BaoCao_CuoiKy.docx` và `.pdf` (19 trang, A4, Times New Roman 12, theo template CSC10014). Kèm minh chứng: `evidence_*.txt`, `bench_offline.py` + `bench_offline_output.txt`, hình `fig_*.png` (`fig_flow_auth.png` vẽ mới). Lần chạy test làm minh chứng: `reports/test-history/20261213T143451Z_571900b` (375 passed, frontend pass).
- **Còn để trống** — Họ tên, MSSV thành viên và cột "Phụ trách" ở Bảng 2.1 (`[TV]`). Tiến độ luồng 1 ghi "Cao" (bảng gốc để trống).
- **Ghi chú trung thực** — Chồng lấn 150/50 ký tự và hiệu chỉnh ngưỡng τ chỉ là hướng phát triển, chưa có trong mã; mã hiện nối vùng qua trang bằng `_join_pdf_regions`.

## Đối chiếu eval giữa hai máy (2026-12-14)

- **Yêu cầu** — Hỏi vì sao máy khác chạy 373/375 test và eval cho kết quả khác máy chính.
- **Kết luận** — 2 test lỗi do `D:\NoteStudy` thiếu `.venv` và code/commit có thể khác máy chính (chưa xác nhận commit). Eval khác nhau chủ yếu do lần chạy 13/12 dùng `--thinking off`, máy kia để mặc định; khi cùng `--thinking off` thì 72/74, sát máy chính. Không sửa mã.
- **Hạn chế giữ nguyên** — S10 (so sánh UDP và TCP) hỏng ổn định với qwen3.5:9b ở cả hai máy; trang 6 bị cắt khỏi ngữ cảnh nhưng trang 7 vẫn có số cổng, nên phần lớn là lỗi sinh câu trả lời. Chi tiết và các hướng sửa đã cân nhắc nằm ở `reports/eval-history/README.md`, mục "Eval chạy trên máy thứ hai".
- **Chưa làm** — Chưa kiểm tra file dump `v2_*` có đúng bản dùng ngày 13/12; chưa chạy Chuong 1, Chuong 2, Lịch sử 12 ở máy thứ hai; chưa thêm hạn chế S10 vào báo cáo `.docx`/`.pdf` cuối kỳ.

## Bổ sung README kiểm thử (2026-12-14)

- **Yêu cầu** — Ghép các phần còn thiếu (E2E, ad hoc, prompt injection với mô hình thật, integration với DB thật) vào mục "Chưa có" của `test_foreveryone/README.md` và thêm cách chạy.
- **Đã làm** — Thêm 3 hàng vào bảng "Chưa có"; thêm mục "Cách chạy cho từng phần còn thiếu" (a–h) và bảng "Ghi chú thử ngẫu hứng". Mỗi mục ghi rõ chạy được ngay hay cần viết thêm.
- **Chưa kiểm chứng** — Các lệnh so sánh cấu hình (`COHERE_API_KEY=` để bỏ reranker, `RERANK_TOP_N`) viết theo mã `evals/run_eval.py` và `config/settings.py`, chưa chạy thử. Hướng Playwright chỉ là đề xuất, chưa có trong repo.
- **Ghi nhận** — Dump `v2_socket`/`v2_ws` là chunking cũ (30/122 đoạn); code hiện tại cho 29 đoạn với Socket, khớp `v6_socket`. Bộ 120 câu dùng `v6`, chép sẵn vào `H:\NoteStudy_diag\evaldumps_120\`.
- **Mốc bộ 120 câu (2026-12-14)** — `qwen3.5:9b` q4_K_M, `--runs 1 --thinking off`, chạy trên máy RTX 5060 Ti: 111/118 đạt, 2 lỗi. Candidate Recall 100%, Context Recall 98,8%, Citation F1 80,5%. Trượt: S12, W05, H16, C104, C112, C212, C218, đều có trang chuẩn trong ngữ cảnh nên lỗi nằm ở bước sinh. Lỗi `invalid or incomplete content`: C201, C113. Đã ghi vào `test_foreveryone/README.md`. Chưa làm: sửa `reports/eval-history/README.md` (W03 là chấm hỏng, lỗi định dạng không riêng Gemma, thêm kết quả q8 và q4-rerun); điều tra lỗi ở `retrieval/ollama_client.py`; kiểm tra Precision thấp có do chunk trải nhiều trang.
- **Model mặc định** — `qwen3.5:9b` q4_K_M. Hai lần chạy 5 dump cho 140/144 và 138/144 (lệch 2 câu, là dao động bình thường); S10, H16, C104 hỏng ở cả hai lần.

## Đánh giá tab REPORT CHÍNH theo đề CSC10014 và feedback (2026-12-14)

- **Phạm vi** — Đã xác minh tab chính là `t.0` (710 đoạn gồm ô bảng), link ban đầu mở ghi chú feedback. Chỉ đánh giá tab chính, không sửa Google Docs. Tiếp theo đối chiếu tiêu chí đề, hai ảnh và minh chứng code/test.
- **Đối chiếu** — Dùng rubric Academic 2026 tr. 7 và kiểm tra thêm bản CT tr. 6–7. Có 4 UC mô tả, FR/NFR theo 3 tính năng, 10 hình nhúng và đánh giá 6 câu. Cùng mốc e6d0f55 ghi 168 và 228 test nhưng cây Git của mốc này thiếu `tests/test_key_functions_matrix.py` và `evals/compare.py`. Lịch sử 375 test thuộc mốc khác (571900b). Cần kiểm tra hình và tổng hợp mức đáp ứng theo góp ý.
- **Hoàn tất** — Đã xem sơ đồ, đối chiếu mốc trang và lưu [đánh giá chi tiết](output/Danh-gia-Report-Chinh-2026-12-14.md). Ước tính 71/100 theo minh chứng trong báo cáo, đáp ứng khoảng 67% góp ý (5 đạt, 6 một phần, 1 thiếu). Kiểm tra đường dẫn nội bộ và chạy lại 5 ca pytest đại diện tại f7a89f7, đều qua trong 1,68 giây. Chưa chạy benchmark live hay chấm demo. Ưu tiên chốt phiên bản, đối chiếu log, thêm phụ lục, sửa mục lục và số hình. Không sửa Google Docs hay mã nguồn.

## Soạn Chapter 4 – Implementation (2026-12-14)

- Đã tạo tab riêng `t.qlp46oulx3qi` ở cuối Google Docs, giữ nguyên REPORT CHÍNH. Đối chiếu mã 0af2a3a và kiểm tra ví dụ trước khi viết bản tiếng Anh.
- Đã ghi và đọc lại đúng 98 đoạn, 23 tiêu đề, 4 listing, 9 liên kết test 4A–4I. Chạy 9 hàm pytest có tham số thành 11 ca offline, 11 passed trong 2,85 giây. Đang kiểm tra phân trang bản xuất PDF, lần tải đầu bị ngắt kết nối.
- **Hoàn tất** — [Mở tab](https://docs.google.com/document/d/1sYuO0Gd0XQvNhqjUkH8QCKJJDGgLZeUtprkIEZQMHtc/edit?tab=t.qlp46oulx3qi). Đọc lại đủ 19 liên kết đến f7a89f7 trên origin/main, cùng nội dung các tệp dẫn với 0af2a3a đã chạy test. Không sửa tab chính. Chưa kiểm tra được ngắt trang PDF vì kết nối bị ngắt cả khi tải lại.

## Thiết kế lại Chapter 3 – System Design (2026-12-14)

- Tạo tab `t.107fiev9aw9i` ngay trước Chapter 4. Đang đối chiếu thiết kế với mã, các hình của nhóm và giao diện giữa ba tính năng.
- **Hoàn tất** — [Chapter 3 – System Design](https://docs.google.com/document/d/1sYuO0Gd0XQvNhqjUkH8QCKJJDGgLZeUtprkIEZQMHtc/edit?tab=t.107fiev9aw9i) gồm kiến trúc, xác thực, ERD, định tuyến và mã giả, ôn tập, Gmail. Kiểm tra lại nội dung sau khi căn chỉnh các đoạn quanh hình, đúng 21 tiêu đề, 5 hình từ REPORT CHÍNH và 6 liên kết mã. Không thay đổi tab cũ. Chưa kiểm tra phân trang do kết nối tải PDF bị ngắt.

## Đánh giá bộ eval 120 câu (2026-12-14)

- Đã tìm thấy bộ câu hỏi, kết quả q4-120 và 5 dump trong H:/NoteStudy_diag/evaldumps_120. Tiếp theo kiểm tra độ phủ, quy tắc chấm và đối chiếu câu trả lời với nguồn.
- Đã chạy lại báo cáo ngoại tuyến và đối chiếu 120 ID, tên tệp, trang, ý khớp. 73 câu gốc giữ nguyên, 47 câu mới. Qwen đạt 111/120, trong đó 9 câu đạt dù thiếu ý theo regex. Đang xác minh các ca chấm nhầm và trang ngoài đáp án.
- **Kết quả** — `reports/eval-history/results_q4_120.jsonl` (qwen3.5:9b, Cohere, thinking off, 1 lượt) có 111/120 đạt (92,5%), 7 trượt và 2 lỗi Ollama C113/C201. 68/73 câu cũ và 43/47 câu mới đạt. 65 câu fact, chỉ 4 follow_up, 4 summary và 1 direct. Mỗi tài liệu nằm riêng. Trên 101 lượt có trang chuẩn và kết quả, Context Recall 98,8%, Citation F1 80,5%, 48 lượt trùng chính xác tập trang. Trong 73 lượt trang ngoài chuẩn, 41 chỉ xuất hiện trong nguồn nhiều trang và có nguồn chứa cả trang chuẩn. S01 trang 10 thực sự có UDP 9999 và chu kỳ 3 giây.
- **Đọc lại** — W05, C104, C218 bị trừ vì cách diễn đạt hoặc ký hiệu tương đương. S12, H16, C212 thiếu nội dung, C112 dùng mũi tên thay dấu ≤. C213 được chấm đạt dù viết `\bigcup` thay ký hiệu tích phân. Thử đáp án sai trực tiếp với `score()` vẫn đạt ở C118 (bỏ dấu âm), H07 (3/4 tỉnh), S19 (lạc đề), S18 (rỗng), C116 (thiếu công thức). 13 nhãn ý thuộc 10 câu bị YAML tách tại dấu phẩy. 21 kiểm thử chấm điểm đạt. Đánh giá dựa trên dữ liệu đã lưu, chưa chạy lượt mô hình mới.
- **Ưu tiên tiếp theo** — Sửa cách chấm công thức, kiểm tra từ chối và đáp án rỗng, đặt nhãn ý trong dấu nháy, bổ sung câu nhiều tài liệu và chạy lặp khi so sánh mô hình.

## Bộ eval bổ sung 30 câu (2026-12-14)

- Tạo bộ riêng gồm 8 câu nhiều tài liệu, 5 hội thoại, 5 tóm tắt, 5 cách viết khó, 4 xung đột và 3 câu có chỉ dẫn chèn trong tài liệu. Đã đối chiếu bộ 120 và luồng chạy. Công cụ hỗ trợ nhiều tệp trong một dump, cần kiểm tra nguồn theo cả tên tệp và trang cho các câu dùng hai tài liệu.
- Đã viết X01–X30 trong `test_foreveryone/eval_questions_extra_30.yaml` và 3 tệp mẫu Word trong `extra_30/`. Đã khắc phục lỗi dấu tiếng Việt khi tạo mẫu bằng PowerShell và đọc lại tiêu đề. Tiếp theo kiểm thử nạp, chấm nguồn và các trường hợp sai.
- **Hoàn tất** — X01–X12 dùng chung DeAn và SoTay, X13–X27 dùng 5 dump cũ, X28–X30 dùng ThuVien riêng. `evals/run_eval.py` hỗ trợ `pages` theo tên tệp, yêu cầu đủ nguồn và kiểm tra các tài liệu cùng dump. Hướng dẫn trong `test_foreveryone/README.md` mục Extra 30. Nạp thử ngoại tuyến bằng embedding giả được 9 đoạn, kiểm tra 150 ID và câu hỏi khác nhau, đủ nguồn, 30/30 đáp án mẫu đạt, ca thiếu nguồn, đảo số liệu và chèn chuỗi cấm bị loại. 23 test chấm điểm và tạo dump đạt, báo cáo q4-120 vẫn 111/118 và 2 lỗi. Chưa chạy mô hình thực cho 30 câu.

- **Lưu 3 lượt chạy 120 câu (2026-12-15)** — `reports/eval-history/` có `results_q4_120.jsonl` (thinking tắt), `results_ollama_thinking_on_120.jsonl` (thinking bật: 111/118 đạt, lỗi W03 và C118) và `results_gemini_120.jsonl` (112/120). Bảng và số liệu thinking bật nằm trong `test_foreveryone/README.md`. Việc tiếp theo: dọn các dòng BLUEPRINT còn trỏ tới `eval_*.jsonl` cũ.

## Chạy Extra 30 trên máy Windows khác (2026-12-15)

- Đã đối chiếu mã chạy, 5 dump 1536 chiều và trạng thái Git. Bộ YAML cùng 3 tệp Word chưa được Git theo dõi. Đóng gói riêng mã cần thiết, câu hỏi, tài liệu mẫu và 5 dump để chuyển máy. Tiếp theo kiểm tra chạy ngoại tuyến từ bản giải nén.
- **Hoàn tất** — `output/NoteStudy-Extra30.zip` (3.860.992 byte) kèm `run_extra30.py`, không kèm .env. Kiểm tra ZIP, giải nén riêng và chạy mô phỏng hai lượt với embedding và câu trả lời giả, mỗi lượt có đủ 30 ID, kết quả riêng và dùng lại dump. Lần kiểm tra đầu chờ nhập Cohere, đã mô phỏng Enter để bỏ qua. Cần Python, Ollama, qwen3.5:9b và Gemini còn quota khi chạy thật trên máy đích.

## Rà soát phần I và II của REPORT CHÍNH (2026-12-15)

- Đã đọc lại tab t.0 và References, đối chiếu mã 5f54c4f. Ask và Summarize đã tách, còn trùng FR04 và dẫn sai nguồn. Đang kiểm tra số liệu thời gian cho ví dụ tiêu chí nghiệm thu.
- **Hoàn tất** — Kiểm tra mặc định Gmail, giới hạn tải lên, lưu tiến độ trình duyệt, UC và NFR. Từ results_gemini_120.jsonl, 115 lượt pdf/search có p50 11,4 giây và p95 21,2 giây (nearest rank), gồm graph và chấm điểm, không đo toàn giao diện. Đề xuất sửa ưu tiên nguồn, mã FR, tiêu chí đo và đặc tả UC. Không sửa Google Docs.

## Biên tập Chapters 1–2 (2026-12-15)

- Tạo tab riêng `t.yo7rgzbl5ed6` trước Chapter 3. Đang soạn lại tiếng Anh, đối chiếu mã yêu cầu, tiêu chí và liên kết đến các nguồn.
- **Hoàn tất** — [Chapters 1–2](https://docs.google.com/document/d/1sYuO0Gd0XQvNhqjUkH8QCKJJDGgLZeUtprkIEZQMHtc/edit?tab=t.yo7rgzbl5ed6). Đọc lại đúng 72 đoạn văn và tiêu đề, 93/93 ô trong 5 bảng và 4 hình nhúng. Đã tách 15 FR, 6 NFR, 10 UC, nêu cách đo và số liệu tham chiếu Gemini. Không chỉnh REPORT CHÍNH. Chưa kiểm tra bố cục PDF.

## Liên kết minh chứng Testing (2026-12-15)

- Đã đọc Testing t.delkjrtyug2, xác định các mục 5.1–5.4. Drive fetch báo 404, list_folder rỗng. Đang kiểm tra quyền truy cập qua trình duyệt.
- Gắn và đọc lại liên kết thư mục người dùng cung cấp tại “Evidence index by test level” ở bảng 5.1. Google yêu cầu đăng nhập lại. Sau xác minh, cần lấy URL từng file trong thư mục và gắn vào các hàng minh chứng, log, bộ câu hỏi và tài liệu chỉ số.
- Sau đăng nhập đã đọc được reports trên Drive, kiểm tra 2 JUnit XML, log pytest, benchmark và 9 JSONL (690 dòng). Tổng số lượt đạt khớp bảng 5.3a. Thư mục chưa chứa hai bộ câu hỏi YAML. Tiếp theo gắn link trong tab Testing và kiểm tra lại.
- **Hoàn tất** — Tab Testing có 34 vị trí liên kết đến 21 tệp và 2 thư mục. Đọc lại đủ 33 nhãn/URL vừa gắn và liên kết bảng 5.1. Bảng 5.3a tách log PDF 120, Office 20, robust 30 cho từng cấu hình. Giữ nguyên hai đường dẫn YAML chưa có tệp trên Drive và số liệu báo cáo.

## Đánh giá Evaluation theo hệ thống (2026-12-15)

- Đã đọc tab Testing và chấm lại thống kê 690 lượt từ 9 log Drive theo mã fc9d89b. Đang kiểm tra mẫu số refusal, nhóm câu lỗi và phạm vi benchmark.
- **Hoàn tất** — Pass và F1 khớp. Nếu mỗi ID có cùng trọng số và lỗi tính trượt, Qwen off 158/170 và Gemini 159/170. Có 13 ca bắt buộc từ chối, S19 cho phép hai hành vi. Citation tính theo 149/147/151 ID, H16 là tóm tắt, D03 bị regex chấm trượt. Chưa có benchmark chất lượng riêng cho ôn tập và Gmail. Không sửa báo cáo, không gọi lại model.

## Cách kiểm thử Feature 2 và 3 (2026-12-15)

- Đã đối chiếu CHECKLIST, README và test ôn tập, tiến độ, Gmail tại fc9d89b. Đang chạy lại test offline và lưu log riêng, không gửi email.
- **Hoàn tất** — `output/f23-20261215-201145/` lưu pytest.txt, results.xml, progress.txt và Phieu-cham.md. 13 test study, 48 test trong ba tệp mail, 4 test Node tiến độ đều đạt. Chưa chạy AI, trình duyệt hoặc Gmail thật. Phiếu chấm đề xuất 5 tệp, 30 thư thử.
