# Lịch sử đánh giá hỏi đáp (eval)

Bộ chạy: `python -m evals.run_eval` (xem `evals/run_eval.py`). Câu hỏi: `evals/questions.yaml` (S01–S20 hỏi Report Socket, W01–W17 hỏi WorkspaceAI; S19, S20 thêm ngày 2026-12-12, nên các lần chạy trước đó có 35 câu, từ đó về sau 37 câu).
Dữ liệu: bản chunk kèm embedding ngoài repo, `H:/NoteStudy_diag/chunks_v2.json` (Report Socket, 30 chunk) và `H:/NoteStudy_diag/chunks_workspace_v7.json` (WorkspaceAI, 122 chunk), tạo ngày 2026-12-06.
Mô hình: Ollama `qwen3:4b` (trừ `eval_notebook_scope_gemini.jsonl` chạy Gemini), 1 lượt mỗi câu, embedding truy vấn bằng Gemini. Ngày chạy: 2026-12-12.

Mỗi dòng của file `.jsonl` là một câu: `score` (passed, checks, idea_score, hits, missed, retrieval), `answer`, `context_pages`, `seconds`.

## Tổng kết

| Lần chạy | Câu | Đạt | Ý đạt | Lượt search | Recall context | MRR context | Recall candidates | Trung vị |
|---|---|---|---|---|---|---|---|---|
| baseline-1212 (mã trước P2a) | 35 | 31/35 | 89% | 30 | 94% | 0.79 | 100% | 4.8s |
| baseline-1212, chỉ câu W | 17 | 14/17 | 86% | 15 | 97% | 0.65 | 100% | 4.1s |
| p2a (lọc mục lục), chỉ câu W | 17 | 14/17 | 84% | 15 | 97% | 0.66 | 100% | 3.9s |

Câu hỏng: baseline: S12, W03, W08, W13. p2a: W03, W08, W13.

## Ghi chú
- S12 hỏng do truy xuất (câu nhiều ý, ngữ cảnh thiếu một trang). W03, W08, W13 có đủ trang trong ngữ cảnh nhưng câu trả lời thiếu một chi tiết.
- P2a: số chunk mục lục/danh mục hình/bảng (trang 2–4) trong ngữ cảnh giảm từ 9 (6 lượt hỏi) xuống 3 (3 lượt). Số câu đạt không đổi (14/17); tỷ lệ ý đạt giảm nhẹ từ 86% xuống 84%, nằm trong dao động giữa các lần chạy.
- Chỉ một lượt mỗi câu, nên chênh lệch nhỏ chưa đủ để kết luận. Muốn so sánh chắc hơn cần `--runs 2` trở lên.
- Thời gian của W13 và W17 dao động lớn giữa hai lần chạy (W13 36 s rồi 69 s; W17 75 s rồi 62 s).

## B1–B2 (2026-12-12): sửa `is_heading_only`, top-k thích ứng cho câu nhiều chủ đề

`eval_b2_topk.jsonl`: 18 câu S, Ollama `qwen3:4b`, 1 lượt. Đạt 17/18 (baseline cũng 17/18 trên các câu S), ý đạt 94%, Recall context 97%, MRR 0,93.
- S12 (câu nhiều ý): Recall context 0,5 → 1,0, ý đạt 0,25 → 0,5. Truy xuất đã đủ trang nhưng mô hình vẫn thiếu 2 trong 4 ý, nên câu vẫn chưa đạt: còn lại là lỗi sinh câu trả lời.
- S10: Recall context 0,67 → 1,0. S09: ý đạt 0,71 → 0,86.
- Không câu nào kém đi. Một lượt mỗi câu, nên chưa kết luận chắc.

## B3–B5 và hoàn tác B2 (2026-12-12)

`eval_after_b5.jsonl`: toàn bộ 35 câu sau B1–B5 (B3 = P2b bỏ qua, B4 = `coverage_note`, B5 = lịch sử không lọc provider và "Tạo lại" tránh bài trước). W17 báo lỗi kết nối vì Ollama đã tắt giữa chừng; so sánh dưới đây bỏ W17 ở cả hai bên (34 câu).

| | Đạt | Ý đạt | Recall context | MRR context |
|---|---|---|---|---|
| baseline-1212 | 30/34 | 88,4% | 93,9% | 0,79 |
| after-b5 (còn B2) | 29/34 | 89,1% | 96,7% | 0,80 |

- S12 và S10 tốt lên về truy xuất, nhưng S12 vẫn không đạt (ý đạt 0,25 → 0,5). W05 từ đạt xuống không đạt (ý đạt 1,0 → 0,5).
- Nguyên nhân W05: router gắn 2 truy vấn phụ cho câu chỉ có một chủ đề, nên B2 nâng ngữ cảnh từ 8 lên 10 đoạn; mô hình 4B viết chung chung và mất từ khóa "digest/snapshot".
- **Quyết định: hoàn tác B2** (xóa `_context_limit`). Nó không làm thêm câu nào đạt mà làm mất một câu. Chưa chạy lại eval sau khi hoàn tác (Ollama đang tắt); kỳ vọng W05 trở lại như baseline vì ngữ cảnh giống hệt.
- Muốn thử lại top-k thích ứng, cần trước hết làm router chỉ tách truy vấn phụ khi thật sự có nhiều chủ đề.

## Quote-then-answer cho qwen3:4b (2026-12-12): đã thử, đã gỡ

`eval_quote.jsonl`: 35 câu, prompt riêng `rag_answer.ollama.md` (mỗi ý: `source_id`, `quote` ≤30 từ, rồi `text`), chỉ cho hỏi đáp thường.

| | Đạt | Ý đạt | Recall context | Trung vị |
|---|---|---|---|---|
| baseline-1212 | 31/35 | 88,8% | 93,9% | 4,8 s |
| quote-4b | 27/35 | 81,2% | 93,9% | 5,5 s |

- Tốt lên: W03 và W13 (hai câu hỏng vì sinh câu trả lời) đạt; W07 đủ ý hơn.
- Kém đi: S05, S06, S14, W05, W09 thiếu ý. Mô hình viết ít ý hơn, các câu quy trình rút còn một dòng (procedure 2/2 → 0/2).
- Nghiêm trọng nhất: **S15** (hỏi tin nhắn có mã hóa đầu cuối không, tài liệu không nói) không còn từ chối mà trả lời "mã hóa bằng UTF-8", tức là bịa. Bắt buộc chép trích dẫn khiến mô hình luôn tìm một câu để chép.
- 10 trong 90 trích dẫn không có nguyên văn trong đoạn nào.
- Truy xuất giống hệt baseline, nên chênh lệch hoàn toàn do bước sinh câu trả lời.
- **Quyết định:** xóa `rag_answer.ollama.md`, gỡ `QuotedAnswerPayload` và `_from_quoted`. Giữ cơ chế `prompts/<tên>.<provider>.md` để thử các bản riêng sau này mà không ảnh hưởng Gemini (gỡ ngày 2026-12-12 vì không dùng).

## Mã hiện tại (2026-12-12)

`eval_current_1212.jsonl`: 35 câu sau P2a, B1, B4, B5, đã hoàn tác B2 và gỡ quote-then-answer. **Đạt 31/35, ý đạt 90%**, Recall context 94%, MRR 0,80, trung vị 3,9 s. Câu hỏng giống hệt baseline (S12, W03, W08, W13). W05 đã đạt lại (xác nhận việc hoàn tác B2), W17 đạt (51 s). Khác baseline duy nhất: S09 ý đạt 0,71 → 1,0.

## Note có tài liệu chỉ trả lời từ tài liệu (2026-12-12)

Lỗi gặp trên app: trong note CalculusII, hỏi "vẽ luồng xử lý hỏi đáp từ lúc upload tới khi có answer" thì Gemini đi nhánh `direct` và bịa kiến trúc RAG của NoteStudy, không có nguồn. Thêm S19 (câu đó) và S20 ("Thủ đô của nước Pháp là gì?") vào `questions.yaml`.

- Lần thử 1, sửa prompt router (`eval_router_scope.jsonl`): S19 đi đúng nhánh tài liệu, nhưng router viết lại truy vấn phụ cho các câu khác nên W05, W09 nhận ngữ cảnh khác và hỏng (30/37). Đã hoàn tác prompt router.
- Lần thử 2, chặn bằng code (`eval_notebook_scope.jsonl`, `eval_notebook_scope_gemini.jsonl`): trong note có tài liệu, `direct` chỉ giữ cho câu xã giao. Ollama **33/37**, ý đạt 89%; câu hỏng vẫn là S12, W03, W08, W13 như baseline; nhóm abstain 4/4. S19 trả lời về luồng gửi tệp của ứng dụng Socket, có nguồn, không bịa NoteStudy (cả Ollama và Gemini). S20 trả "Tài liệu được chọn không có đủ thông tin" (cả hai). S18 (lời chào) vẫn đi `direct` (cả hai).

## Lịch sử hội thoại không mang tên tệp (2026-12-12)

Lỗi gặp trên app (note CalculusII): hỏi "Hãy tóm tắt những ý chính có trên file". Chọn cả hai tệp thì chỉ có tóm tắt Chuong 1; chỉ chọn Chuong 2 thì báo "Không tìm thấy tệp đã lập chỉ mục theo tên này". Nguyên nhân: câu hỏi không khớp mẫu tóm tắt nên đi qua bước viết lại; bước này chép "Chuong 1.pdf" từ trích dẫn của các câu trả lời cũ, nên phạm vi bị thu hẹp về Chuong 1, hoặc báo lỗi khi Chuong 1 không nằm trong tệp đang chọn.

Sửa: lịch sử bỏ trích dẫn tên tệp, tiêu đề mục theo tệp và mục "Nguồn"; tên tệp chỉ có trong câu đã viết lại thì không báo lỗi (`resolve_document(strict=False)`); mẫu tóm tắt nhận "những ý chính có trên file/tệp".

`eval_history_files.jsonl`: Ollama 33/37, ý đạt 89%, câu hỏng như trước (S12, W03, W08, W13); follow_up 2/2.

## Chunker adaptive-v3: tiêu đề mục qua trang (2026-12-12)

Thay đổi: nhận diện tiêu đề bỏ IP/năm/số thập phân và câu đánh số; tiêu đề mục mang sang phần đầu trang sau (trừ PPTX); tiêu đề đặt lên đầu văn bản embed và BM25. Dữ liệu: hai dump thật từ Supabase của cùng tệp `Report Socket .pdf`, Note ";" (`adaptive-v2`, 30 chunk) và Note "Mạng máy tính" (`adaptive-v3`, 29 chunk). Chỉ chạy S01–S20 (Ollama `qwen3:4b`, 1 lượt); W chưa chạy vì WorkspaceAI chưa lập chỉ mục lại.

- `eval_socket_v2_1212.jsonl`: **18/20**, ý 93%, recall ngữ cảnh 91%. Hỏng S10, S12 (thiếu trang trong ngữ cảnh).
- `eval_socket_v3_1212.jsonl`: **19/20**, ý 93%, recall ngữ cảnh 98%. S12 đạt (recall 0,5 → 1,0: p10:c0 giờ mang tiêu đề "6. Những khó khăn gặp phải và giải pháp"), S10 đạt.
- Chạy lặp 3 lượt S05, S10, S12 trên mỗi chỉ mục cho kết quả giống hệt lượt đầu.
- **S05 hỏng ở v3** dù ngữ cảnh có đủ trang 8 và chunk bảng giống hệt v2: mô hình liệt kê đúng các bước nhưng bỏ tên frame `file_ready`, `file_chunk`, `file_end`, `file_ack`. Đây là lỗi sinh câu trả lời khi thứ tự ngữ cảnh đổi, không phải lỗi truy xuất.

W01–W17 trên WorkspaceAI (`eval_ws_v7_1212.jsonl` = dump `chunks_workspace_v7.json` cũ, 122 chunk; `eval_ws_v3_1212.jsonl` = Note "Mạng máy tính", `adaptive-v3`, 140 chunk): cùng **14/17**, recall ngữ cảnh 97% → 100%, MRR 0,65 → 0,77. Chạy lặp 3 lượt: W09 hỏng ổn định ở v3 (mô hình báo thiếu thông tin), W13 v3 1/3 (cũ 0/3). Nguyên nhân W09: câu đánh số không còn làm tiêu đề nên dòng nối tiếp bị tách sang chunk khác ("4. Verify each claim in two stages. Align the quote…" bị cắt khỏi phần "Then check the claim…"), số chunk tăng 122 → 140. Đã sửa (`adaptive-v4`): dòng nối tiếp ở lại cùng vùng với dòng đánh số. Cần lập chỉ mục lại và đo lại.

### adaptive-v4 (2026-12-12)

Lập lại thật trong Note "Mạng máy tính": WorkspaceAI 122 chunk (v3: 140), Report Socket 29 chunk. Ollama `qwen3:4b`.

- `eval_ws_v4_1212.jsonl`: **13/17**, recall ngữ cảnh 93%, MRR 0,80. Hỏng W03, W08 (như cũ), **W04, W05 (mới)**. Lặp 3 lượt: W09 3/3 (v3 0/3), W13 3/3 (v3 1/3), W02/W07 3/3; **W04, W05 0/3 ở v4, 3/3 ở v3**.
- W04, W05 hỏng ở truy xuất: trang cần (p28, p15) có trong 20 ứng viên nhưng rơi khỏi top 8 khi số và độ dài chunk các trang khác đổi (p14 12 → 7 chunk, p25 11 → 7, p28 2 → 1). Thứ hạng sát ngưỡng 8, không phải nội dung chunk sai.
- Lỗi phát hiện thêm: dòng chữ hoa bị nhận nhầm là tiêu đề rồi mang qua trang và đặt vào văn bản tìm kiếm: "(UI)." 15 chunk, "BÁO CÁO CUỐI KỲ" 14, "APPROVED." 5 (dòng xuống dòng của câu). Có từ v3.
- `eval_socket_v4_1212.jsonl`: **19/20**, recall 98%, giống v3. Lặp 3 lượt: S10, S12 3/3; S05 0/3 (lỗi sinh câu trả lời, như v3).

Quyết định: hoàn tác về `adaptive-v2` (bản cũ 14/17 W, 18/20 S) vì v4 kém hơn ở W. Muốn thử lại hướng mang tiêu đề qua trang thì cần chặn tiêu đề giả chữ hoa trước.

## Cohere rerank-v3.5 trên chỉ mục v2 (2026-12-12)

`evals/run_eval.py` chọn reranker như `api/main.py` (Cohere → local → NoOp). Dump: `chunks_workspace_v7.json`, `socket_v2.json` (Note ";"). Ollama `qwen3:4b`. So với NoOp (`eval_ws_v7_1212.jsonl`, `eval_socket_v2_1212.jsonl`):

- `eval_ws_cohere_1212.jsonl`: **14/17** (như NoOp), MRR ngữ cảnh 0,65 → **0,95**. W11, W12 lần đầu lỗi Cohere 429 (key dùng thử), chạy lại sau 1 phút thì đạt.
- `eval_socket_cohere_1212.jsonl`: **18/20**, MRR 0,97 (như NoOp).
- Lặp 3 lượt (`eval_cohere_repeats_1212.jsonl`): W08 3/3 (NoOp hỏng), S12 3/3 (NoOp 0/3), S10 3/3 (NoOp 0/3; lượt đầu hỏng); **W09 0/3** (NoOp 3/3), **S05 0/3** (NoOp 3/3), W13 0/3, W02 3/3.
- W09 và S05 có đủ trang trong ngữ cảnh; chỉ thứ tự đổi (W09: hai chunk p25 tách ra vị trí 1 và 5, mô hình trích p24). Lỗi sinh câu trả lời của `qwen3:4b` nhạy với thứ tự ngữ cảnh.
- Trung vị thời gian 3,7 s → 5,4 s. Cohere hết lượt (429) làm câu hỏi lỗi hẳn: `with_retries` chỉ chờ khoảng 3–4 s, graph không quay về thứ tự RRF.

### Gemini trên các câu còn hỏng (2026-12-12)

`eval_gemini_cohere_fails_1212.jsonl`: `gemini-3.1-flash-lite` + Cohere, chỉ mục v2, 2 lượt/câu. **W08, W09, W13, S05, S12 đạt 2/2**: cùng ngữ cảnh mà `qwen3:4b` bỏ ý, nên đó là lỗi của mô hình. W03 hỏng 2/2 (Gemini cũng viết `100 \times \frac{…}`: lỗi regex chấm). S10 hỏng 2/2: trang 6 không vào top 8 (recall 0,667), lỗi truy xuất. Trung vị 3,8–4,4 s.

### qwen3:8b + Cohere (2026-12-12)

`OLLAMA_CHAT_MODEL=qwen3:8b` (cũng làm router), Cohere, chỉ mục v2. Mô hình ở `H:\Ollama\models`, dùng 6,2 GB VRAM (GPU 7,35/8,15 GB).

- `eval_ws_qwen8b_cohere_1212.jsonl`: **17/17**, ý 94%, trung vị 6,8 s. W03 đạt (8B viết `100 ×` thường), W08, W09, W13 đạt.
- `eval_socket_qwen8b_cohere_1212.jsonl`: **17/20**, ý 87%, trung vị 5,9 s. Hỏng S05, S06 (thiếu `chat_ack`, 1 lượt), S10.
- Lặp 3 lượt (`eval_qwen8b_repeats_1212.jsonl`): W08, W09, W13 3/3; **S05 0/3** (bỏ tên frame, 20 s/câu), **S10 0/3** (trang 6 ngoài top 8; câu trả lời còn nói UDP dùng gửi tin nhắn), S12 3/3.

### Vì sao S05 lúc đạt lúc hỏng (2026-12-12)

App ngày 2026-12-06 (exchange 47, 50; `qwen3:4b`, cùng câu "Trình bày quy trình truyền tệp qua TCP.") giữ đủ tên frame; ngày 2026-12-12 (exchange 149, 150) thì không. Chạy lại `eval_s05_order_1212.jsonl` (chỉ mục v2, 3 lượt mỗi ô):

| Mô hình | Reranker | Câu eval ("các bước…") | Câu app ("quy trình…") |
|---|---|---|---|
| qwen3:4b | NoOp | 3/3 · ngữ cảnh 8, 6, 8… | 3/3 · 8, 6, 6, 10, 8… |
| qwen3:4b | Cohere | 0/3 · **8, 8**, 6, 6… | 3/3 · 8, 6, 8… |
| qwen3:8b | NoOp | 0/3 · 8, 6, 8… | 0/3 · 8, 6, 6, 10, 8… |
| qwen3:8b | Cohere | 0/3 · **8, 8**, 6, 6… | 3/3 · 8, 6, 8… |

Với 4B: hỏng đúng khi chunk bảng p8:c1 đứng ngay sau đoạn mở đầu p8:c0. Thứ tự này do reranker và cách hỏi quyết định. Builder không gộp chunk liền kề. 8B không ổn định hơn 4B ở câu này.

## Đánh giá trích dẫn theo trang (2026-12-13, tính lại offline)

`python -m evals.run_eval --report <file.jsonl>` (đặt `PYTHONIOENCODING=utf-8` trên Windows) tính lại từ kết quả đã lưu, không gọi mô hình. Trang được trích = trang trong `sources` của câu trả lời cuối (sau kiểm chứng), mở rộng `page_number..page_end`; một trang là cặp (tệp, trang). Precision/Recall/F1/All Expected/Exact Match là trung bình theo câu có `pages` (mỗi câu lấy trung bình các lượt trước); câu không có trang chuẩn, câu từ chối (`insufficient: true`) và câu `direct` bị loại (cột "Không có nguồn chuẩn"). Trang thiếu/ngoài chuẩn là tổng qua các lượt. "Ngoài chuẩn" chỉ là ngoài danh sách `pages` đã khai, chưa chắc là nguồn sai. Recall candidate/context lấy từ `score.retrieval` đã lưu lúc chạy.

Giới hạn: các file cũ không lưu `sources`, nên dùng `score.cited_pages` và coi mọi trang là của tài liệu của câu hỏi (đúng vì mỗi dump chỉ có một tệp). Chưa có kết quả cho Lịch sử 12, Chương 1, Chương 2 (chưa có dump). Một lượt mỗi câu, Ollama `qwen3:4b`, Cohere.

Socket (20 câu, 15 có trang chuẩn) + WorkspaceAI (17 câu, 15 có trang chuẩn), file `H:/NoteStudy_diag/v5work/eval_v{2,6,7}.jsonl` (ngoài repo, chạy 13/12):

| Dataset | Pass | Candidate Recall | Context Recall | Citation Precision | Citation Recall | Citation F1 | All Expected | Exact Match | Trang thiếu | Ngoài chuẩn |
|---|---|---|---|---|---|---|---|---|---|---|
| v2 · Socket | 18/20 | 100.0% | 95.6% | 82.2% | 88.9% | 84.3% | 73.3% | 53.3% | 4 | 7 |
| v2 · WorkspaceAI | 14/17 | 100.0% | 96.7% | 83.3% | 81.1% | 79.1% | 66.7% | 53.3% | 5 | 6 |
| v6 · Socket | 19/20 | 100.0% | 95.6% | 80.6% | 80.0% | 77.9% | 60.0% | 40.0% | 7 | 8 |
| v6 · WorkspaceAI | 10/17 | 86.7% | 83.3% | 58.9% | 63.3% | 57.8% | 53.3% | 33.3% | 9 | 9 |
| v7 · Socket | 19/20 | 100.0% | 95.6% | 78.3% | 83.3% | 78.8% | 66.7% | 40.0% | 6 | 9 |
| v7 · WorkspaceAI | 13/17 | 100.0% | 93.3% | 78.9% | 83.3% | 77.8% | 73.3% | 53.3% | 4 | 7 |
| v7 · Tổng | 32/37 | 100.0% | 94.4% | 78.6% | 83.3% | 78.3% | 70.0% | 46.7% | 10 | 16 |

- Ba tầng tách rời: ở v7 candidate recall 100% và context recall 94,4% nhưng citation recall 83,3%: nguồn đã đến mô hình, câu trả lời cuối chỉ trích một phần trang chuẩn.
- v7 so với v2 (một lượt, chưa đủ kết luận): Socket citation F1 84,3% → 78,8%, nhiều trang ngoài chuẩn hơn (7 → 9) do chunk xuyên trang kéo thêm trang; WorkspaceAI F1 79,1% → 77,8%, recall 81,1% → 83,3%.
