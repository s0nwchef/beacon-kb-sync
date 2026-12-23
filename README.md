# beacon-kb-sync

Scrapes the OptiSigns help center into clean Markdown and incrementally syncs it to an OpenAI Vector Store with a persistent delta manifest.

## Setup and run

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.sample .env
python main.py --dry-run
```

For a live OpenAI run, set `OPENAI_API_KEY` (or alias `API_KEY`) and `DRY_RUN=false`, then run `python main.py`.

## Docker

```bash
docker build -t beacon-kb-sync .
docker run --rm -e DRY_RUN=true beacon-kb-sync
docker run --rm -e API_KEY=... beacon-kb-sync
```

## Chunking and logs

The Vector Store uses static chunking with 800 max tokens per chunk and 200 tokens of overlap. Logs record local estimated chunk counts and OpenAI `file_counts` reported totals, alongside `added`, `updated`, and `skipped` article counts.

## OptiBot System Prompt

```
You are OptiBot, the customer-support bot for OptiSigns.com.
• Tone: helpful, factual, concise.
• Only answer using the uploaded docs.
• Max 5 bullet points; else link to the doc.
• Cite up to 3 "Article URL:" lines per reply.
```

## Job and Assistant

- Daily job logs: [GitHub Actions workflow](https://github.com/s0nwchef/beacon-kb-sync/actions/workflows/daily-sync.yml)
- Assistant screenshot: [`docs/assistant-screenshot.png`](docs/assistant-screenshot.png)
