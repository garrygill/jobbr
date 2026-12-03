# Models, licences and costs

Jobbr uses only open-weight models, served locally by Ollama (MIT). Weights are downloaded on demand and are not part
of this repository; each has its own licence.

| Model | Role | Licence | Download (GB) | RAM (GB) |
| --- | --- | --- | --- | --- |
| qwen3:4b | reasoning | Apache-2.0 | 2.6 | 8 |
| qwen3:8b | reasoning | Apache-2.0 | 5.2 | 16 |
| qwen3:14b | reasoning | Apache-2.0 | 9.3 | 24 |
| qwen2.5:7b | reasoning | Apache-2.0 | 4.7 | 16 |
| qwen2.5:1.5b | reasoning | Apache-2.0 | 1.0 | 4 |
| mistral:7b | reasoning | Apache-2.0 | 4.4 | 16 |
| mistral-nemo:12b | reasoning | Apache-2.0 | 7.1 | 24 |
| phi4-mini | reasoning | MIT | 2.5 | 8 |
| granite3.3:8b | reasoning | Apache-2.0 | 4.9 | 16 |
| bge-m3 | embeddings | MIT | 1.2 | 4 |
| bge-large | embeddings | MIT | 0.67 | 4 |
| all-minilm | embeddings | Apache-2.0 | 0.05 | 2 |
| nomic-embed-text | embeddings | Apache-2.0 | 0.27 | 2 |
| qwen2.5vl:7b | vision | Apache-2.0 | 6.0 | 16 |
| granite3.2-vision | vision | Apache-2.0 | 2.4 | 8 |

Sizes are approximate. Check each model's page for its current licence text before commercial use.

**Without any model** Jobbr uses hashed 384-dimension embeddings and rule-based writing. Everything works; prose is
plainer and semantic matching is weaker.

## Other components

FastAPI (MIT), SQLAlchemy (MIT), LangGraph (MIT), Playwright (Apache-2.0), Docling (MIT, optional), Sentence
Transformers (Apache-2.0, optional), PostgreSQL (PostgreSQL licence), pgvector (PostgreSQL licence), Redis 7
(RSALv2/SSPL; swap in Valkey, BSD-3, if you prefer), Next.js (MIT), Tailwind CSS (MIT), ReportLab (BSD), python-docx (MIT).

## What it costs

| Item | Cost |
| --- | --- |
| Jobbr, models, database, queue | $0 |
| Running on a machine you already own | electricity |
| Renting a server instead | whatever the VPS costs (a 4 vCPU / 8 GB box handles the small tier) |
| Job source APIs, Google/Microsoft OAuth apps | $0 for personal use |

There are no Jobbr accounts, licences, credits or premium features.
