import asyncio
import json
import os
import re
from pathlib import Path

from crawl4ai import AsyncWebCrawler
from crawl4ai.async_configs import BrowserConfig, CrawlerRunConfig, CacheMode, LLMConfig
from crawl4ai.chunking_strategy import FixedLengthWordChunking
from crawl4ai.extraction_strategy import LLMExtractionStrategy
from dotenv import load_dotenv
from models.schemas import ResultSchema


async def main():
    """
    Crawl a URL and extract structured JSON data using LLM.
    
    Args:
        url: The URL to crawl
        schema: JSON schema for extraction
        output_dir: Directory to save results (optional)
        prompt: Custom prompt for LLM extraction (optional)
        api_key: API key for cloud providers (not needed for the default local Ollama provider)
    """
    # Free local LLM by default: Ollama needs no API key or credits.
    # To use a cloud provider instead, set LLM_PROVIDER (e.g. "openai/gpt-4o")
    # and put its key in .env as LLM_API_KEY or OPENAI_API_KEY, then re-run.
    provider = os.getenv("LLM_PROVIDER", "ollama/qwen2.5:7b")
    if provider.startswith("ollama/"):
        api_token = "ollama"  # LiteLLM placeholder; Ollama itself needs no key
        base_url = os.getenv("OLLAMA_HOST", "http://localhost:11434")
    else:
        api_token = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
        base_url = os.getenv("LLM_BASE_URL") or None
        if not api_token:
            print(f"Warning: No API key provided for provider {provider}. "
                  "Set LLM_API_KEY or OPENAI_API_KEY in .env")
    
    # Configure browser settings
    browser_config = BrowserConfig(
        headless=True,
        verbose=False
    )
    
    # Load instruction from file (accept either prompts/ or prompt/ folder name)
    instruction = None
    for prompt_path in ("prompts/extraction_prompt.txt", "prompt/extraction_prompt.txt"):
        try:
            with open(prompt_path, "r") as f:
                instruction = f.read()
            break
        except FileNotFoundError:
            continue
    if instruction is None:
        print("Warning: extraction_prompt.txt not found. Using default instruction.")
        instruction = "Extract structured data in the Results heading 2 which has the URL started with https://n8n.io/workflows/ according to the schema."

    # Small local models tend to reply with XML (<block><title>...) instead of the JSON
    # array crawl4ai expects inside <blocks>, which breaks its parser. Force the format.
    instruction += """

OUTPUT FORMAT - MANDATORY:
Return ONLY <blocks> followed by a valid JSON array followed by </blocks>.
Example: <blocks>[{"title": "...", "description": "...", "url": "https://n8n.io/workflows/...", "name": "..."}]</blocks>
Do NOT output XML elements like <block><title>...</title></block>. Do NOT use markdown code fences.
Inside <blocks> there must be ONLY JSON that json.loads() can parse.
Each object must have exactly the keys: title, description, url, name.
Copy the title and url exactly from the content; make url absolute (https://n8n.io/workflows/<slug>/).
Set name to the same value as title. Keep description to at most 20 words, based only on the card content.
Extract ONLY workflow template cards (listed under "Featured AI templates"): entries whose URL
in the content matches https://n8n.io/workflows/<numeric-id>-<slug>/ . IGNORE integrations/apps
(e.g. "OpenAI - integration", app lists like "12happy" or "2Chat"), the "Start with your stack"
section, category links, creators, navigation and footer. NEVER invent or guess a URL: if the
content does not show a workflow URL with a numeric ID for an entry, skip that entry.
If the content contains no workflow, output <blocks>[]</blocks>.
"""

    url = "https://n8n.io/workflows/categories/ai/"
    # 1. Define the LLM extraction strategy
    llm_strategy = LLMExtractionStrategy(
        llm_config=LLMConfig(
            provider=provider,
            api_token=api_token,
            base_url=base_url
        ),
        schema=ResultSchema.model_json_schema(),
        extraction_type="schema",
        instruction=instruction,
        # Small chunks: a local 7B model lazily returns only a few items (or truncates)
        # when handed one huge section with 30 workflow cards in it.
        chunk_token_threshold=500,
        overlap_rate=0.1,
        apply_chunking=True,
        input_format="markdown",  # or "html", "fit_markdown"
        # max_tokens must fit a whole chunk's JSON: crawl4ai may hand the model one
        # large section (all Featured cards), and truncating mid-JSON loses the chunk.
        extra_args={"temperature": 0.0, "max_tokens": 4096}
    )
    
    # 2. Configure the crawler run with the extraction strategy
    run_config = CrawlerRunConfig(
        extraction_strategy=llm_strategy,
        cache_mode=CacheMode.BYPASS,
        # n8n loads the workflow cards via JS after the initial render;
        # magic mode scrolls the page and the delay lets the cards appear.
        # (wait_until="networkidle" times out on this site, so don't use it.)
        magic=True,
        delay_before_return_html=8,
        # Split the markdown into fixed 500-word pieces before extraction instead of
        # the default heading/paragraph sections (which yields one giant chunk).
        chunking_strategy=FixedLengthWordChunking(chunk_size=500)
    )
        
    output_dir = "output"
    os.makedirs(output_dir, exist_ok=True)

    # Initialize the crawler
    async with AsyncWebCrawler(config=browser_config) as crawler:
        # Run the crawler with LLM extraction
        result = await crawler.arun(url=url, config=run_config)
        
        # Display results
        print(f"Crawl successful: {result.success}")
        if not result.success:
            print(f"Error: {result.error_message}")
            return
        
        # Process extracted content
        if hasattr(result, 'extracted_content') and result.extracted_content:
            print("\nExtracted JSON data:")
            try:
                extracted_data = json.loads(result.extracted_content) if isinstance(result.extracted_content, str) else result.extracted_content
                if isinstance(extracted_data, dict):
                    extracted_data = [extracted_data]

                # Drop failed chunks and hallucinated/non-workflow entries (e.g. integrations
                # with invented URLs): real workflow URLs are /workflows/<numeric-id>-<slug>/
                # AND must literally appear in the crawled markdown (a local model can invent
                # plausible-looking URLs for app/integration entries that have no workflow URL).
                markdown_text = result.markdown.raw_markdown if hasattr(result, 'markdown') and result.markdown else ""
                valid_data = [
                    item for item in extracted_data
                    if isinstance(item, dict)
                    and not item.get("error")
                    and re.match(r"^https://n8n\.io/workflows/\d+-", item.get("url") or "")
                    and (item.get("url") or "").rstrip("/") in markdown_text
                ]
                dropped = len(extracted_data) - len(valid_data)
                if dropped:
                    print(f"Dropped {dropped} error/non-workflow block(s)")
                extracted_data = valid_data

                print(json.dumps(extracted_data, indent=2))
                
                # Save the extracted JSON if output directory is specified
                if output_dir:
                    output_path = Path(output_dir)
                    output_path.mkdir(exist_ok=True, parents=True)
                    
                    # Create filename from URL
                    url_filename = url.replace("://", "_").replace("/", "_").replace("?", "_")
                    if len(url_filename) > 100:
                        url_filename = url_filename[:100]
                    
                    # Save JSON and markdown
                    json_file = output_path / f"{url_filename}.json"
                    markdown_file = output_path / f"{url_filename}.md"
                    
                    with open(json_file, "w", encoding="utf-8") as f:
                        json.dump(extracted_data, f, indent=2)
                    
                    with open(markdown_file, "w", encoding="utf-8") as f:
                        f.write(result.markdown.raw_markdown if hasattr(result, 'markdown') and result.markdown else "")
                    
                    print(f"\nExtracted JSON saved to: {json_file}")
                    print(f"Markdown content saved to: {markdown_file}")
                
                # Show usage statistics if available
                if hasattr(llm_strategy, 'show_usage'):
                    llm_strategy.show_usage()
                
            except Exception as e:
                print(f"Error processing extracted content: {e}")
        else:
            print("\nNo structured data was extracted or extraction failed.")

if __name__ == "__main__":
    load_dotenv(override=True)
    asyncio.run(main()) 