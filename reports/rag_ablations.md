# RAG ablations

Answer model: `ollama:phi3:latest` · judge: `answer-key (data/gold/eval_v2_rubric.json)` · 30 in-syllabus + 6 out-of-syllabus questions.

| Variant | Correct % | Answered % | Textbook support % | Off-syllabus declined % | Latency s |
|---|---|---|---|---|---|
| B0 · Closed-book LLM | 93.3 | 100.0 | 0.0 | 0.0 | 26.6 |
| B1 · BM25 top-3 | 90.0 | 93.3 | 58.1 | 50.0 | 52.3 |
| A1 · Hybrid (BM25+dense, RRF) | 83.3 | 93.3 | 63.3 | 50.0 | 50.0 |
| A2 · Hybrid + rerank | 66.7 | 86.7 | 68.5 | 100.0 | 34.7 |
| FULL · Full TRACE (+selector, neighbours) | 83.3 | 86.7 | 68.9 | 100.0 | 30.8 |
| EXT · Textbook-only (no LLM) | 36.7 | 90.0 | 100.0 | 100.0 | 0.9 |