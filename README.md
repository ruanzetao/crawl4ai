# Crawl4AI Examples

A collection of progressive Python examples using [Crawl4AI](https://github.com/unclecode/crawl4ai) to crawl pages, extract structured data with a local or cloud LLM, crawl multiple URLs concurrently, and manage authenticated browser profiles.

## Project Structure

```text
crawl4ai/
├── 1.simple_crawl.py         # Basic single-page crawl to Markdown
├── 2.llm_extract.py          # Structured JSON extraction with LLM (Ollama default / OpenAI)
├── 3.multi_url_crawler.py    # Concurrent multi-URL crawling with rate limiting & robots.txt
├── 4.crawl_with_profile.py   # Authenticated crawling using a persistent browser profile
├── 5.update_profile.py       # Interactive CLI to create, list, test, and delete browser profiles
├── models/
│   └── schemas.py            # Pydantic schema (ResultSchema) for structured extraction
├── prompts/
│   └── extraction_prompt.txt # Prompt instructions for LLM extraction
├── .env.example              # Environment variable template
└── requirements.txt          # Python dependencies
```

## Setup

### 1. Create a virtual environment and install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium
```

### 2. Configure LLM provider (for `2.llm_extract.py`)

By default, `2.llm_extract.py` uses a free local LLM via **Ollama** (`ollama/qwen2.5:7b`) with no API key required:

```bash
brew install ollama
brew services start ollama
ollama pull qwen2.5:7b
```

To use a cloud provider like OpenAI instead, copy `.env.example` to `.env` and fill in your credentials:

```bash
cp .env.example .env
# Set LLM_PROVIDER=openai/gpt-4o and OPENAI_API_KEY=sk-...
```

## Usage

Activate the virtual environment first (`source .venv/bin/activate`), then run any script:

1. **Simple Crawl** — crawls `https://n8n.io/workflows/categories/ai/` and saves Markdown to `output/crawl_result.md`:
   ```bash
   python 1.simple_crawl.py
   ```

2. **LLM Structured Extraction** — crawls the page (waiting for JS-rendered workflow cards), extracts structured JSON matching `models/schemas.py`, and saves both `.json` and `.md` to `output/`:
   ```bash
   python 2.llm_extract.py
   ```

3. **Multi-URL Concurrent Crawler** — reads workflow URLs from the extracted JSON and crawls them concurrently with `SemaphoreDispatcher`, `RateLimiter`, and `robots.txt` checks:
   ```bash
   python 3.multi_url_crawler.py
   ```

4. **Authenticated Crawl with Profile** — crawls a login-protected page using a saved Chromium profile and saves Markdown, HTML, and a screenshot:
   ```bash
   python 4.crawl_with_profile.py
   ```

5. **Browser Profile Manager** — interactive tool to create, update, list, test, or delete persistent browser profiles:
   ```bash
   python 5.update_profile.py
   ```
