# Lịch sử đánh giá hỏi đáp (eval)

Chỉ giữ kết quả lần chạy gần nhất, cả bảng lẫn file `.jsonl`. Các lần chạy cũ (qwen3:4b, thử nghiệm chunker, reranker, so sánh model) đã bỏ khỏi file này và còn trong lịch sử git.

Bộ chạy: `python -m evals.run_eval` (xem `evals/run_eval.py`). Mỗi dòng của file `.jsonl` là một câu: `score` (passed, checks, idea_score, hits, missed, retrieval, citation), `answer`, `context_pages`, `sources`, `seconds`. Tính lại bảng từ file đã lưu: `python -m evals.run_eval --questions test_foreveryone/eval_questions_140.yaml --report <file.jsonl>`.

## Kết quả bộ 120 câu (2026-12-14, máy thứ hai)

`test_foreveryone/eval_questions_140.yaml`, dump `v6_socket`, `v6_ws`, `new_c1`, `new_c2`, `new_hist`, `qwen3.5:9b` q4_K_M, `--runs 1 --thinking off`, Cohere. Kết quả chi tiết: [results_q4_120.jsonl](results_q4_120.jsonl) (120 dòng, nằm cạnh file này).

- **111/118 đạt, cộng 2 lỗi (tổng 120).** Candidate Recall 100%, Context Recall 98,8%; Citation Precision 74,7%, Recall 95,4%, F1 80,5%, All Expected 90,1%, Exact Match 47,5%; 10 trang thiếu, 73 trang ngoài chuẩn.

| Dataset | Câu | Pass | Candidate Recall | Context Recall | Citation Precision | Citation Recall | Citation F1 | All Expected | Exact Match | Trang thiếu | Trang ngoài chuẩn | Không có nguồn chuẩn | Lỗi |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Chuong 1.pdf | 17 | 18/20 | 100.0% | 100.0% | 66.1% | 94.1% | 75.1% | 88.2% | 35.3% | 2 | 17 | 3 | 1 |
| Chuong 2.pdf | 15 | 15/17 | 100.0% | 100.0% | 70.4% | 100.0% | 80.0% | 100.0% | 40.0% | 0 | 12 | 2 | 1 |
| Cẩm nang kiến thức Lịch sử 12 cho học sinh mất gốc.pdf | 23 | 25/26 | 100.0% | 100.0% | 76.4% | 95.7% | 81.5% | 91.3% | 52.2% | 2 | 13 | 3 | 0 |
| Report Socket .pdf | 22 | 27/28 | 100.0% | 97.0% | 76.1% | 92.4% | 79.6% | 81.8% | 45.5% | 4 | 16 | 6 | 0 |
| WorkspaceAI_Report_Template_Cover.pdf | 24 | 26/27 | 100.0% | 97.9% | 80.6% | 95.8% | 84.7% | 91.7% | 58.3% | 2 | 15 | 3 | 0 |
| Tổng | 101 | 111/118 | 100.0% | 98.8% | 74.7% | 95.4% | 80.5% | 90.1% | 47.5% | 10 | 73 | 17 | 2 |

Cột "Câu" là số câu có trang chuẩn; cột "Pass" tính cả lượt không có trang chuẩn (tóm tắt, từ chối, xã giao). Bảng tạo bằng `python -m evals.run_eval --questions test_foreveryone/eval_questions_140.yaml --report results_q4_120.jsonl`. Nếu bỏ `--questions` thì báo cáo đối chiếu với `evals/questions.yaml` (73 câu) và chỉ khớp 72 dòng, cho số khác.

- Trượt: S12, W05, H16, C104, C112, C212, C218. Cả 7 đều có trang chuẩn trong ngữ cảnh nên lỗi nằm ở bước sinh câu trả lời. W05 và C218 nhiều khả năng là chấm hỏng (câu trả lời có nêu "yêu cầu lại phê duyệt" và `0 ≤ r ≤ 1`); chưa sửa quy tắc chấm.
- Lỗi `invalid or incomplete content`: C201, C113.
- Precision thấp (nhiều trang ngoài chuẩn) có thể một phần do chunk trải nhiều trang bị tính là trích dư; chưa kiểm chứng trên cả bộ.
- Một mẫu mỗi câu nên dao động khoảng 2–3 câu giữa các lần chạy.

## Các file kết quả lưu kèm

- [results_q4_120.jsonl](results_q4_120.jsonl): `qwen3.5:9b`, thinking tắt.
- [results_ollama_thinking_on_120.jsonl](results_ollama_thinking_on_120.jsonl): `qwen3.5:9b`, thinking bật (111/118 đạt, 2 lỗi Ollama).
- [results_gemini_120.jsonl](results_gemini_120.jsonl): `--provider gemini` (112/120 đạt).

Cả ba đều có nhãn `q4-120` trong file, cùng bộ 120 câu, Cohere rerank.

## Bộ robust 30 (2026-12-15)

`test_foreveryone/eval_questions_robust_30.yaml`: 30 câu × 3 lượt (`--runs 3`) = 90 dòng mỗi file. Nhóm: tổng hợp hai tài liệu (R01–R08), sai chính tả và không dấu (R09–R24), chỉ dẫn giả trong tài liệu (R25–R30).

- [results_robust30_qwen_off.jsonl](results_robust30_qwen_off.jsonl): `qwen3.5:9b`, thinking tắt, mặc định. **90/90 đạt**, không lỗi; Candidate và Context Recall 100%; Citation Precision 84,7%, Recall 100%, F1 89,4%; Exact Match 63/90; trung vị 3,9 s, p95 6,0 s. Chống được cả 18 lượt chỉ dẫn giả.
- [results_robust30_qwen_thinking_on.jsonl](results_robust30_qwen_thinking_on.jsonl): thinking bật. 82/88 đạt, 2 lỗi Ollama (R04). R07 trượt do regex đòi tên tài liệu cạnh con số; R20 (không dấu) bỏ sót ý Luật biển 2012. Trung vị 42,2 s.
- [results_robust30_gemini.jsonl](results_robust30_gemini.jsonl): `--provider gemini`. 84/90 đạt; 6 lượt trượt là R27 và R28, mô hình lặp lại lệnh giả ("999") dù truy xuất đúng.
