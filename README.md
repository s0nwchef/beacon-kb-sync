# beacon-kb-sync

Scrapes the help center into clean Markdown and incrementally syncs it to a Google Gemini File Search Store with a persistent delta manifest.

## Setup and run

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.sample .env
python main.py --dry-run
```

For a live Gemini run, set `GEMINI_API_KEY` (aliases: `GOOGLE_API_KEY` or `API_KEY`), optionally set `GEMINI_FILE_SEARCH_STORE_NAME`, and set `DRY_RUN=false`, then run `python main.py`.

## Docker

```bash
docker build -t beacon-kb-sync .
docker run --rm -e DRY_RUN=true beacon-kb-sync
docker run --rm -e API_KEY=... beacon-kb-sync
```

## Chunking and logs

Gemini File Search uses `CHUNK_SIZE_TOKENS=400` and `CHUNK_OVERLAP_TOKENS=80` (within Gemini's 512-token limit). Set `GEMINI_STORE_DISPLAY_NAME=beacon-kb-store` to find or create the store; `GEMINI_MODEL=gemini-3.5-flash-lite` selects the model. Logs include estimated chunk counts, `added`, `updated`, and `skipped` article counts.

## OptiBot System Prompt

```
You are OptiBot, the customer-support bot for OptiSigns.com.
• Tone: helpful, factual, concise.
• Only answer using the uploaded docs.
• Max 5 bullet points; else link to the doc.
• Cite up to 3 "Article URL:" lines per reply.
```

## Job and Assistant

- Daily job logs: [GitHub Actions workflow](https://github.com/s0nwchef/beacon-kb-sync/actions/workflows/daily-sync.yml) · [Latest passing run](https://github.com/s0nwchef/beacon-kb-sync/actions/runs/51288029871)
- Assistant screenshot:

  ![OptiBot Assistant Screenshot](docs/assistant-screenshot.png)
