"""System test (offline): đo thời gian các bước không gọi AI của NoteStudy. Chạy: python reports/final-report/bench_offline.py"""
import random, statistics, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ingest.tokenizer import VietnameseTokenizer
from retrieval.bm25 import compute_exact_bm25_scores
from retrieval.fusion import ReciprocalRankFusion
from retrieval.models import PersistedBM25Chunk, RetrievedChunk

random.seed(7)
tok = VietnameseTokenizer()
words = ("học máy mạng máy tính giao thức tcp udp gói tin cổng kết nối tệp truyền dữ liệu "
         "đồ thị thuật toán sắp xếp tìm kiếm vector cơ sở dữ liệu bảo mật mã hóa trang tài liệu "
         "sinh viên bài tập hạn nộp chương mục khái niệm định nghĩa ví dụ").split()

def corpus(n):
    out = []
    for i in range(n):
        text = " ".join(random.choice(words) for _ in range(130))  # ~800 ký tự / đoạn
        t = tok.tokenize(text)
        out.append(PersistedBM25Chunk(chunk_id=f"c{i}", doc_id="d", filename="f.pdf", page_number=1 + i // 4,
                                      chunk_index=i % 4, content=text, term_freqs=t.term_freqs, doc_len=t.doc_len))
    return out

def timed(fn, repeat=20):
    xs = []
    for _ in range(repeat):
        t0 = time.perf_counter(); fn(); xs.append((time.perf_counter() - t0) * 1000)
    return statistics.median(xs), max(xs)

print("Bước | Kích thước | Trung vị (ms) | Lớn nhất (ms)")
q = tok.tokenize("giao thức tcp truyền tệp qua cổng kết nối như thế nào").tokens
for n in (100, 400, 1000, 4000):
    c = corpus(n)
    med, mx = timed(lambda: compute_exact_bm25_scores(query_tokens=q, corpus=c, top_k=20))
    print(f"BM25 top-20 | {n} đoạn | {med:.2f} | {mx:.2f}")
text = " ".join(random.choice(words) for _ in range(130))
med, mx = timed(lambda: tok.tokenize(text), repeat=200)
print(f"Tokenize 1 đoạn | ~800 ký tự | {med:.3f} | {mx:.3f}")
def mk(p, i): return RetrievedChunk(chunk_id=f"{p}{i}", doc_id="d", filename="f.pdf", page_number=1, chunk_index=i, content="x", score=1.0, source="vector")
vec = [[mk("v", i) for i in range(20)] for _ in range(4)]
kw = [[mk("k", i) for i in range(20)] for _ in range(4)]
rrf = ReciprocalRankFusion(k=60)
med, mx = timed(lambda: rrf.fuse(vector_results=vec, keyword_results=kw, max_results=20), repeat=200)
print(f"RRF fuse | 4 truy vấn x 2 nhánh x 20 | {med:.3f} | {mx:.3f}")
