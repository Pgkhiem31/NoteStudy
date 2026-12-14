# Chapter 5. Evaluation

This chapter describes how NoteStudy was verified and measured. It has two parts. The first part (Sections 5.1 to 5.7) covers **software testing**: whether the code does what it is designed to do, from single functions up to the whole application running against live cloud services. The second part (Sections 5.8 to 5.12) covers **answer-quality evaluation**: whether the question-answering feature finds the right pages, writes complete and grounded answers, cites the right sources, and refuses when the document has no answer. Section 5.13 states the limitations of both parts.

## 5.1 Evaluation strategy

NoteStudy answers questions about a student's uploaded documents. A question passes through a LangGraph pipeline: `route_query` → `rewrite_query` → (`vector_search` ‖ `keyword_search`) → `fuse_candidates` (Reciprocal Rank Fusion) → `rerank_candidates` (Cohere) → `select_context` → `generate_grounded_answer` (summary questions use `read_overview`, small talk uses `generate_direct_answer`). Around the pipeline sit a FastAPI service, a Supabase back end (authentication, Postgres with row-level security, file storage) and a React front end.

Because the system depends on four external services (Supabase, Gemini, Cohere, Ollama) and a non-deterministic language model, no single kind of test is enough. The strategy uses five layers. Each layer trades speed and determinism against realism.

| Layer | What is real | What is replaced | Cost and speed | Where it runs | Purpose |
|---|---|---|---|---|---|
| Unit tests | One function or class | Everything else | Free, milliseconds | Any machine, every commit | Correctness of logic (chunking, fusion, citations, routing, scoring) |
| Integration tests with mocked services | The FastAPI app, the account router, the LangGraph pipeline, the retrievers | Supabase (HTTP stub), chat model, embedder, reranker | Free, about 1 s each | Any machine, every commit | That the components agree with each other at their interfaces |
| Live integration tests | One real service per test | Nothing for that service | Uses quota, about 3 to 12 s | Machine with keys and Ollama | That each external service behaves as the code assumes |
| System test | The complete application, a real user session, all four services | Nothing | Uses quota, about 40 s | Machine with keys and Ollama | End-to-end behaviour as a user experiences it |
| RAG quality evaluation | The complete pipeline with real models | The database (a stored index "dump") | Hours for 120 questions | GPU machine | Answer quality, citation quality, latency |

The first two layers run in every `pytest` call and need no network. The last three are switched on explicitly (`NOTESTUDY_LIVE=1`, `NOTESTUDY_SYSTEM=1`, or the evaluation script), so a normal test run never spends quota or depends on a service being available.

## 5.2 Test environment

| Item | Value |
|---|---|
| Language and runtime | Python 3.10, `pytest` 9.2 with `pytest-asyncio` (automatic mode) |
| Front end | React with TypeScript; Node test files run with Node's built-in runner |
| Chat model | `qwen3.5:9b` (q4_K_M) served by Ollama; `gemini-3.1-flash-lite` for one comparison run |
| Embedding | Gemini `gemini-embedding-001` |
| Reranker | Cohere `rerank-v3.5` |
| Database and storage | Supabase (Postgres with pgvector, row-level security, Storage bucket) |
| Evaluation machine | Windows 11, NVIDIA RTX 5060 Ti with 16 GB of video memory |
| Test configuration | `Settings(_env_file=None, ...)` in the offline tests, so a developer's `.env` can never change a result |

## 5.3 Unit tests

Unit tests check one component at a time with no network and no shared state. There are **324** of them. They cover the parts of the system that are pure logic and where a silent mistake would corrupt answers.

| Area | File | Tests | What is verified |
|---|---|---|---|
| Adaptive chunker | `test_adaptive_chunker.py` | 79 | Heading detection (numbered headings, IP addresses, years and decimals must not be taken as headings), table and list handling, overlap, chunk size limits, page ranges of multi-page chunks |
| Fixed chunker | `test_chunker.py` | 6 | Baseline splitting and overlap |
| Citations | `test_citations.py` | 48 | Mapping answer claims to chunk identifiers, dropping claims that cite unknown chunks, page-range formatting, de-duplicated sources, escaping of document text |
| Query routing | `test_routing.py` | 82 | Choosing `pdf`, `direct` or summary mode; language detection; document-name resolution; ambiguous names; follow-up questions |
| Rank fusion | `test_fusion.py` | 5 | Reciprocal Rank Fusion order, ties and de-duplication |
| BM25 and tokenizer | `test_tokenizer_bm25.py` | 4 | Vietnamese tokenization, term frequencies, scoring |
| Embedding and chat clients | `test_gemini_clients.py` | 12 | Request shape, retry on transient errors, error mapping to Vietnamese user messages |
| Batched indexing | `test_batched_index.py` | 5 | Chunks are staged in batches and committed once |
| Office documents | `test_office_ingest.py` | 5 | Text extraction from Word files, sections as page units |
| Dump builder | `test_build_dump.py` | 1 | Building an evaluation index from files |
| Study tools | `test_study.py` | 13 | Flashcards, quizzes and mind maps: answer position after shuffling, rejecting malformed items, per-file failure isolation, escaping |
| Note and scope logic | `test_notes.py`, `test_document_scopes.py` | 5 | A question restricted to named or ticked documents searches only those documents |
| Math rendering | `test_math.py` | 13 | LaTeX and formula handling in answers |
| Evaluation scoring | `test_eval_scoring.py` | 22 | The scorer used in Section 5.9 (idea matching, fabrication check, citation precision, recall and F1, retrieval rank) behaves as documented |
| Mail helpers | `test_mail_units.py` | 24 | Parsing, address handling and draft building |

Tests that guard past defects carry a description of the defect in their name. Examples are a numbered sentence not being treated as a heading, a failed history save not discarding a computed answer, and a summary that names its failed batches.

## 5.4 Integration tests with mocked services

These tests start the real FastAPI application and send HTTP requests to it through an in-process transport. The router, the account store, the LangGraph pipeline and the Supabase retrievers are real code. Only the outside is replaced:

- **Supabase** is a stub (`httpx.MockTransport`) that returns fixed rows and records every request.
- **The chat model** is a test double that returns structured answers. It can be steered to produce a greeting route or an "insufficient context" answer.
- **The embedder and reranker** are deterministic doubles.

There are **57** tests in this layer.

| File | Tests | Scenario |
|---|---|---|
| `test_e2e.py` | 1 | A real PDF is extracted and indexed. Both the Gemini path and the Ollama path answer, and the stored citation points to the page that was actually indexed. The Ollama request is checked field by field (model, `stream: false`, context size, system and user messages). The run is repeated with per-node timing switched on and must give the same answer. |
| `test_account_routes.py` | 6 | Authentication on every private route, cross-site request refusal, upload then index then answer using the user's scoped token, PDF and Word files, heartbeats during slow indexing, a dropped upload connection, deleting a file before its stored bytes, study decks saved, pruned and returned when saving fails |
| `test_ask_history.py` | 21 | The ask route saves exactly one exchange. A failed or unauthorized save does not lose the answer. A streamed answer reports stages, parts and a final event. Failures do not leak internal text and are not saved. A client disconnect cancels the work. |
| `test_integration_ask.py` | 5 | See below |
| `test_mail.py`, `test_mail_send.py` | 24 | Mail connection, synchronisation, draft approval and sending with the provider stubbed |

The five tests in `test_integration_ask.py` target the seams between the HTTP route and the real graph. The stub serves two ready files and honours the document filter that arrives in each search call.

| Test | Check |
|---|---|
| Unscoped question | Both files are searched and cited. The search calls carry no document filter. The saved exchange stores the same sources that were returned. |
| One file ticked (`doc_ids`) | Vector search and keyword search both send that file's identifier. Only that file appears among the sources. |
| Small talk | The question is answered directly. No search call is made. There are no sources. The exchange is still saved. |
| Unanswerable question | The answer is saved with `insufficient_context = true` and an empty source list. |
| Follow-up question | The previous question and its answer text reach the query rewriter, and both exchanges are stored in order. |

## 5.5 Live integration tests

`tests/test_live.py` calls the real services, a few times each, to confirm that the assumptions made by the mocks are true. The file is skipped unless `NOTESTUDY_LIVE=1`. A service with a missing key, or Ollama when it is not running, skips only its own tests.

| Test | Service | Assertion |
|---|---|---|
| Authentication endpoint | Supabase | `/auth/v1/settings` answers 200 for the publishable key and lists the external providers |
| Query embedding | Gemini | Two different Vietnamese queries give two different vectors of the same size (more than 100 dimensions) |
| Reranking | Cohere | Among three passages, the one stating the scholarship deadline is ranked first |
| Routing | Ollama | A greeting is routed `direct` and a document question is routed `pdf`, using the application's own router prompt |
| Full path | Gemini, Cohere, Ollama | A real PDF is ingested and embedded, then the question "When is the scholarship application deadline?" is asked. The answer must contain "15" and the first cited source must be page 2 of the file. |

Two points about the design are worth recording. First, the routing test initially failed because it used a short prompt written for the test; the model then labelled a document question as small talk. It passes when the application's real router prompt and message layout are used, which shows that the prompt is part of the behaviour under test. Second, the Cohere test failed with HTTP 429 (rate limit) on an exhausted key and passed after the key was replaced. Live tests therefore depend on quotas, and a red result must be read together with the error text.

## 5.6 System test

`tests/test_system.py` is the closest the project gets to a user acceptance test. It imports the production application object (`api.main`), logs in with a real email-and-password account on the real Supabase project, and drives the application over HTTP. It is skipped unless `NOTESTUDY_SYSTEM=1`. The account's credentials are read from the environment and are never printed.

The test runs these steps in one session:

1. **Access control.** A request with no token and a request with a forged token are both refused with 401. Reading a note that does not exist, and asking a question in it, return 404.
2. **Create.** A note named `__systest__` is created.
3. **Upload and index.** The two-page fixture PDF is uploaded. The test polls the upload list until the status becomes `ready` (the background job extracts text, chunks it, embeds with Gemini and stores the chunks in Supabase). It checks that the document has two pages and that the note reports one ready file.
4. **Ask.** "When is the scholarship application deadline?" is asked with the Ollama provider. The answer must not be marked insufficient, must contain "15", must cite page 2 of the file first, and must carry a stored exchange identifier greater than zero (identifier zero would mean that saving failed).
5. **Follow-up.** "So which month is that?" is asked. This only makes sense with the previous turn, so a correct answer ("9") proves that history is saved and passed to the rewriter. The note's history must list both questions in order.
6. **Clean-up.** The note is deleted (204). Reading it again returns 404, and it is gone from the note list. Deletion sits in a `finally` block, and notes called `__systest__` that a crashed earlier run left behind are removed at the start of the next run.

The first version of this test was split into two tests. The second then failed with "Event loop is closed", because the production module keeps HTTP connections that belong to the event loop in which they were first used. The test was merged into a single test, and the reason is noted in the code. The final run passed in 42.5 seconds.

What the system test does not cover: row-level security between two different users (only one test account exists), deletion of the stored object in the Storage bucket (checked only through the API), the Gemini chat provider (the test defaults to Ollama), Google sign-in and the mail feature.

## 5.7 Test execution results

All suites are executed and archived by `tests/record_run.py`. Each run saves the JUnit XML, the full pytest output, the front-end check output and a `summary.json` under `reports/test-history/<UTC time>_<commit>/`, and appends one line to `reports/test-history/history.csv`.

The most recent run, with live and system tests switched on:

| Item | Value |
|---|---|
| Run identifier | `20261214T191051Z` at commit `e8c173c` |
| Tests collected | 387 |
| Passed | 387 |
| Failed, errors, skipped | 0, 0, 0 |
| Duration | 79.0 s |
| Front-end checks | pass |

The 387 tests split into 324 unit tests, 57 integration tests with mocked services, 5 live integration tests and 1 system test. Without the two environment switches the same command runs 381 tests in about 27 to 45 seconds, and the 6 live and system tests are reported as skipped.

The history file shows how the suite grew with the project. Every run is recorded with a note stating what changed.

| Run (UTC) | Tests | Failures | Note |
|---|---|---|---|
| 2026-12-11 | 203 | 0 | Ask history saving (integration) and mail helpers (unit) added |
| 2026-12-12 | 236 | 0 | Adaptive chunker v4, top-k and prompt changes, regression tests for each fix |
| 2026-12-13 | 375 | 0 | Evidence run for this report |
| 2026-12-14 | 381 | 0 | Five mocked integration tests for the ask route |
| 2026-12-14 | 387 | 0 | Live and system tests added and executed |

Two entries in the history are worth reading. One change (adaptive top-k for multi-topic questions) was reverted the same day after the quality evaluation showed that it broke question W05, and the test count dropped from 212 to 211 accordingly. This shows the two parts of the chapter working together: unit tests protect behaviour, and the quality evaluation decides whether a behaviour change is an improvement.

## 5.8 Answer-quality evaluation: goals and method

The quality evaluation answers four questions:

1. Does the system retrieve the document page that contains the answer?
2. Does the answer state all the necessary points without inventing others?
3. Do the cited sources point to the right pages?
4. When the document has no answer, does the system refuse?

The evaluation script `evals/run_eval.py` calls the same question-answering path that the application uses (routing, hybrid BM25 plus vector search, RRF fusion, Cohere rerank keeping 8 passages, answer generation and citation checking). It then scores each answer with fixed rules. No language model acts as the judge, so the same answer always receives the same score and runs are reproducible.

To make a run independent of the database, each document is indexed once into a stored **dump** that holds its chunks, BM25 term statistics and embeddings. The script loads the dumps and serves them through the same retriever interfaces that Supabase uses, so retrieval, reranking and generation are the real code.

## 5.9 Dataset and metrics

### Dataset

The set contains **120 questions** over **5 PDF documents**. Each question is asked within one document.

| Document | Questions |
|---|---|
| Network programming report (Vietnamese) | 28 |
| Project report on a workspace assistant | 27 |
| History 12 study guide | 26 |
| Calculus 2B, Chapter 1 (functions of several variables) | 21 |
| Calculus 2B, Chapter 2 (multiple integrals) | 18 |

By type: 65 fact look-ups, 12 multi-point questions, 12 questions the document cannot answer (the system must refuse), 9 "why" questions, 9 questions in English, 4 procedures, 4 follow-up questions, 4 summaries and 1 small-talk message.

Every question declares its expected result in a YAML file: the **gold pages** that contain the answer, the **required ideas** (each idea is a group of regular expressions; the idea counts as present if any expression matches), the **forbidden strings** that reveal fabrication, and the **expected behaviour** (route, search or summary mode, answer language, and whether the system should refuse).

### Per-question pass or fail

A question **passes** when every check that applies to it holds.

| Check | Meaning |
|---|---|
| `route` | The question is routed correctly (document question, or direct reply for small talk) |
| `mode` | The correct mode is chosen: `search` or `overview` (summary) |
| `language` | The answer language matches (an English question must get an English answer) |
| `ideas` | All required ideas appear in the answer |
| `no_fabrication` | No forbidden string appears |
| `answered` | If the document has the answer, the system must not refuse |
| `abstained` | If the document has no answer, the system must refuse |
| `cites_expected_page` | The cited sources include at least one gold page |

The **idea score** is the number of required ideas present divided by the number required, averaged over questions. It is finer than pass or fail: an answer that misses one of four ideas scores 0.75 but is counted as a failure.

### Retrieval metrics

These apply to questions in search mode that have gold pages, and are measured at two points in the pipeline: **candidate** (the reranked list before it is cut to 8 passages) and **context** (the passages actually placed in the model's prompt).

- **Recall** is the share of gold pages that appear. A passage spanning several pages covers all of them.
- **Rank** is the position of the first passage containing a gold page.
- **MRR** (mean reciprocal rank) is the average of 1/rank, with 0 when the page is not found.

Reading the two points together locates a fault. Low candidate recall means search missed the page. High candidate recall with low context recall means the reranker or the context selection dropped it. High on both with a failed answer means the fault is in generation.

### Citation metrics

The set of (file, page) pairs in the final sources is compared with the gold pages. A source "pages 8 to 9" counts as both pages.

- **Precision** is the share of cited pages that are gold pages (low means extra pages are cited).
- **Recall** is the share of gold pages that are cited (low means pages are missing).
- **F1** is `2·P·R / (P + R)`.
- **Exact Match** is the number of questions whose cited pages equal the gold pages exactly.

### Operational metrics

- **Latency** is the time from sending the question to receiving the answer. It includes one Gemini embedding call. The median (p50) and the 95th percentile (p95) are reported.
- **Errors** are questions with no result because the model returned empty or truncated content. They are not scored and are reported separately.

## 5.10 Results of the default configuration

Configuration: `qwen3.5:9b` (q4_K_M) through Ollama with thinking switched off, Cohere rerank, Gemini embeddings, one run per question (`--runs 1`).

| Metric | Value |
|---|---|
| Questions passed | 111 of 118 scored (two questions, C113 and C201, hit the Ollama incomplete-content error and were not scored) |
| Idea score (mean) | 94.2% |
| Candidate Recall | 100% |
| Context Recall | 98.8% (MRR 0.91) |
| Citation Precision | 74.7% |
| Citation Recall | 95.4% |
| Citation F1 | 80.5% |
| Exact Match | 48 of 101 questions |
| Latency | median 10.6 s, p95 about 18 s |

**Findings.**

- **Retrieval is the strong point.** The correct page nearly always reaches the model (candidate recall 100%, context recall 98.8%). Most failures happen in answer generation, where the model omits a point although the right page is in its prompt.
- **Citations are complete but over-inclusive.** Recall (95.4%) is much higher than precision (74.7%): the system cites the right pages but often adds others. Part of this is a measurement effect, because a passage that spans several pages is counted as several pages even when only one is a gold page, and that passage may still contain the correct information.
- **Refusal works.** All 11 questions that test refusal were refused correctly, and no answer contained a forbidden string.
- **All seven failures are missing ideas.** They are S12, W05, H16, C104, C112, C212 and C218, each with the gold page present in the prompt. H16 is a summary question.

### Latency by question group

Latency was computed from the stored `seconds` field of the 118 error-free rows.

| Group | Runs | p50 | p95 | Max |
|---|---|---|---|---|
| All | 118 | 10.6 s | 17.8 s | 159.1 s |
| Ordinary questions | 101 | 10.7 s | 16.4 s | 18.0 s |
| Refusals | 12 | 8.9 s | 9.2 s | 9.3 s |
| Summaries | 4 | 72.1 s | 146.8 s | 159.1 s |
| Small talk | 1 | 4.3 s | | |

Ordinary questions are stable (between 10.1 and 11.0 s per document at the median). Refusals are faster because no long answer is written. Summaries are about seven times slower, because the whole document is read in several passes.

### Latency by pipeline step

The pipeline can now record the time spent in each graph node (`GraphService.run(..., timings=...)`, stored as a `timings` field per question and summarised as median and maximum per step). The steps of interest are routing, query rewriting, vector and keyword search, reranking and answer generation. Search nodes run in parallel, so step times do not add up to the total. This measurement was added after the 120-question run, so per-step figures are not yet part of the results above. Time to first token is not measured, because the Ollama client requests a complete response (`stream: false`) and the answer is assembled and its citations verified before it is shown.

## 5.11 Comparison with two other configurations

The same 120 questions and the same scoring were run on two further configurations, to show that the measurement works across models.

| Configuration | Passed | Idea score | Candidate Recall | Context Recall | Citation F1 | Median | p95 |
|---|---|---|---|---|---|---|---|
| `qwen3.5:9b`, thinking on | 111/118 | 93.7% | 97.5% | 94.1% | 79.6% | 17.1 s | 98.5 s |
| `gemini-3.1-flash-lite` | 112/120 | 91.6% | 95.6% | 91.7% | 78.4% | 11.4 s | 21.8 s |

With thinking on, two questions (W03 and C118) hit the Ollama error, and three summaries ran for a very long time (210 s, 1351 s and 1876 s), which inflates the tail. With Gemini, eight questions failed: six lacked the gold page in the context or were refused, and two missed ideas.

The three configurations pass within two or three questions of each other. Since each question was run once, differences of that size are inside the run-to-run variation (Section 5.13) and do not show that one model is better.

## 5.12 Summary of results

| Question | Evidence | Result |
|---|---|---|
| Is the code correct at component level? | 324 unit tests | All pass |
| Do components work together? | 57 integration tests with mocked services | All pass |
| Do the real services behave as the code assumes? | 5 live tests | All pass (one run needed a replacement Cohere key after a rate limit) |
| Does the whole application work for a real user? | 1 system test | Pass |
| Does retrieval find the right page? | 120-question evaluation | Context Recall 98.8% |
| Are answers complete and not fabricated? | Same | 111 of 118 passed, idea score 94.2%, no forbidden strings |
| Are citations right? | Same | Recall 95.4%, Precision 74.7%, F1 80.5% |
| Does the system refuse without evidence? | Same | 11 of 11 |
| Is it fast enough? | Same | Median 10.6 s, p95 about 18 s (summaries about 72 s) |

## 5.13 Limitations and threats to validity

**Software tests**

- **Mocks can drift from reality.** The integration layer proves that components agree with each other, not that Supabase or the models behave the same way. The live and system tests exist for that reason, but they cover few cases.
- **Live and system tests are quota-dependent and slow.** They are not part of every run. A failure may come from a service limit, and the Cohere rate-limit failure above is an example.
- **Single-user system test.** There is one test account, so isolation between users (row-level security) is checked only by refusing missing and forged tokens. Adding a second account would close this gap.
- **No load, security-scanning or accessibility testing** was done. Concurrency is exercised only in the form of overlapping search calls and heartbeats during indexing.
- **Front-end coverage is small.** Two Node test files cover answer streaming and progress labels. There is no browser-driven test of the interface.

**Quality evaluation**

- **One run per question.** The model answers differently each time, and the number of passed questions varies by about two to three between runs. Smaller differences are not conclusive. Running each question several times (`--runs 3` or more) would reduce this.
- **Regular-expression grading.** Idea matching can mark a correct answer wrong when it is worded very differently (for example a formula written in LaTeX), and it cannot detect an invented point that is not on the forbidden list. A model-based judge (faithfulness and answer relevancy) would complement it.
- **Citation Precision is pessimistic** for passages that span several pages, as explained in Section 5.10.
- **Small and narrow dataset.** Five documents, mostly Vietnamese text, do not represent every kind of document (scanned images, tables, slides). Latency depends on one GPU and on network calls to Gemini and Cohere.
- **Error cases are excluded.** The two Ollama incomplete-content errors are removed from the pass rate, so the true pass rate is slightly lower if those questions are counted as failures (111 of 120, or 92.5%).

**Future work.** Run each question several times; add a model-based judge; give a page-aware precision for multi-page passages; measure per-step latency on a 30 to 50 question stratified sample; add a second system-test account for isolation; and widen the dataset to more document types.
