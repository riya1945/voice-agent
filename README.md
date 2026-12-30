# Voice AI agent for repair visits

Calls customers about tomorrow's repair visits, collects the details and builds the technician schedule. Calls are simulated in text and all data is mock data.

- Test case results: [results/test_case_results.md](results/test_case_results.md)
- Integration design: [docs/integration_design.pdf](docs/integration_design.pdf)
- Fine-tuning samples: [samples/training_samples.jsonl](samples/training_samples.jsonl)
- - Demo video: [watch here](https://www.loom.com/share/d10b8a91029f45a0ada04e7e157142af)
- - LangSmith traces: [successful run](https://aws.smith.langchain.com/public/dbfa4985-2d83-4c29-931d-c4ac920d06c2/r/01a2c595-bd37-766f-8bac-ea83c0dd3893?start_time=2026-12-30T06%3A14%3A14.583861Z), 
[failed run](https://aws.smith.langchain.com/public/b33e0cc9-f583-465b-ada3-09082407a219/r/01a2c596-1f3b-7441-b137-b602a35d331c?start_time=2026-12-30T06%3A14%3A39.675942Z)
## Setup

Needs Python 3.11+ and Docker.

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env           # Windows: copy .env.example .env
docker compose up -d
```

Put `GROQ_API_KEY` and `LANGSMITH_API_KEY` in `.env`. If `LLM_MODEL` is empty, simple keyword rules are used in place of the model. The tests use this mode, and it only understands the scripted customers.

## Run

```bash
python -m app.main run               # all 10 calls, then the waiting list
python -m app.main cases             # the 8 test cases
python -m app.main chat --visit 4    # type the customer's replies yourself
python -m app.main trace             # one good and one failed LangSmith trace
python -m app.main faq "Is there a warranty on repairs?"
python -m pytest -q
```

All except `faq` and `pytest` reset the demo data.

Queries, after `run`:

```bash
docker compose exec postgres psql -U repair -d repair -c "\d schedule"
docker compose exec postgres psql -U repair -d repair -f /queries/schedule_by_technician.sql
docker compose exec mongo mongosh repair --quiet /queries/one_transcript.js
docker compose exec mongo mongosh repair --quiet /queries/human_cases.js
```

## Flow

![Flow](docs/flow_diagram.png)

1. The calling agent plays the key menu and saves every response. It retries once on no answer and allows 3 wrong keys.
2. The detail agent asks for the problem, landmark and time, and converts the replies to JSON.
3. If the customer asked something, it is answered from `data/faq.md` (RAG) or passed to a human.
4. The decision agent uses plain rules, not the LLM, so the same input always gives the same decision and a clear reason.

Danger words and "do not call" are checked in code before the model runs. If the model fails, the visit goes on hold and a human gets it.

## Databases

PostgreSQL has customers, visits, technicians, waiting list, call responses and the schedule. These are linked to each other and have to be correct, so foreign keys, transactions and constraints help.

MongoDB has transcripts, extracted JSON and decision logs. Every call has a different length and different fields, and it is read back as one document.

Double booking is blocked by `UNIQUE (technician_id, visit_date, slot_id)` on `schedule`. `tests/test_double_booking.py` tries it with two calls at the same time.

## Assumptions and limits

- No answer, unclear time, urgent and "do not call" keep the slot until a human checks, because the customer has not cancelled.
- "I will not be home" frees the slot unless they pick another time.
- Waiting list customers are called and have to accept.
- Requests for another day go to a human.
- Any technician can do any job, and travel time is ignored.
- FAQ search is TF-IDF, so it matches words and not meaning.
- There is no screen for closing human cases.
