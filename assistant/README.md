# Ask CoolTwin: retrieval-augmented assistant

Ask a question in plain English and get an answer that cites the project documents and, when a number is needed, runs the CoolTwin simulator instead of letting the language model guess.

```
question ─► hybrid search (BM25 + embeddings) ─► confident enough? ─ no ─► "The CoolTwin documents do not cover that."
                                                       │ yes
                                                       ▼
             8 passages ─► language model ◄─► tools: rank_fixes, ten_year_cost (physics engine)
                                                       │
                                                       ▼
                       check: every citation exists, every number is in a source or a tool result
```

| Part | File | What it does |
|---|---|---|
| Passages | `corpus.py` | Splits the complete guide, README and hardware notes into 100-word passages that keep their page and heading |
| Search | `retrieve.py` | BM25 written in NumPy, WordLlama embeddings (256 dimensions, CPU only), joined by reciprocal rank fusion |
| Tools | `tools.py` | Two functions the model can call; they run the calibrated room through the real April 2024 weather |
| Model | `llm.py` | Client for any OpenAI-compatible endpoint: Gemini, OpenAI, Groq or a local Ollama server |
| Answer | `ask.py` | Prompt, tool loop, refusal, citation and number checks |
| Evaluation | `evaluate.py`, `eval/` | 80 labelled questions: 50 answerable, 20 off-topic, 10 that need the simulator |

## Run it

```bash
pip install -r requirements-ai.txt
python -m assistant.ask --passages "Can the ceiling panel drip?"     # search only, no key needed

export LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
export LLM_MODEL=<a model your provider lists>
export LLM_API_KEY=<your key>                                         # never commit this
python -m assistant.ask "Which fix should I buy first with 3000 rupees a room?"
```

On Windows PowerShell use `$env:LLM_MODEL="..."` instead of `export`.

## Results

| Held-out questions (25 answerable, 10 off-topic) | Right passage first | In top 3 | In top 5 | In top 8 | MRR |
|---|---:|---:|---:|---:|---:|
| Keyword search (BM25) | 40% | 68% | 72% | 84% | 0.55 |
| Embeddings | 44% | 64% | 76% | 76% | 0.57 |
| **Hybrid** | 48% | 72% | 76% | 80% | 0.62 |

The confidence gate refused 9 of 10 off-topic questions and let through 24 of 25 answerable ones. On the development questions hybrid search scored MRR 0.82 and found the passage in the top 8 for 96%.

Settings (passage length, BM25 constants, fusion constant, refusal threshold, number of passages) were chosen on the 35 development questions. The 35 held-out questions were kept for reporting. The set is small, so one question moves a held-out score by 4 points.

### Full answers with open-source models

The same 35 held-out questions plus 10 that need the simulator, run on a free Colab T4 GPU with [`open_llm_evaluation.ipynb`](open_llm_evaluation.ipynb):

| Model | Answer holds the right fact | Off-topic refused | Simulator called when needed | Simulator questions right | Passed citation and number checks |
|---|---:|---:|---:|---:|---:|
| Qwen 2.5 7B | 64% (16 of 25) | 10 of 10 | 3 of 10 | 3 of 10 | 93.3% |
| Llama 3.1 8B | 44% (11 of 25) | 10 of 10 | 9 of 10 | 3 of 10 | 82.2% |

Search finds the right passage more often than these small models use it, and tool use is the weakest part: Qwen often answers without running the simulator, and Llama runs it more often but gets no more of them right. The citation and number checks flag many weak answers, not all of them. A larger model can be tried by changing `LLM_MODEL`.

The questions were written from the documents, not collected from real users, so expect lower scores on real questions.

## Limits

- Text inside figures and tables of the guide is read as plain text, so a few table rows lose their column names.
- The number check confirms that a figure appears in a source, not that it was used in the right place.
- The simulator describes one calibrated top-floor room; the room's sensor readings are simulated until the field pilot.
