# Autonomous Lead Enrichment Agent

This is a small Python program I made to collect basic company details from websites.

You give it company domains. It opens the home page and pages like about, team, company, contact and pricing. Then it removes scripts, styles and menu text, so only clean text is left. This clean text goes to an LLM. The reply is checked with Pydantic, so the output always comes in the same format.

For each company, the output has:

- company_overview: two sentences about the company
- target_audience_icp: who the product is made for
- contact_points: public email ids found on the site
- key_leadership: name and role of key people, and LinkedIn link only if it is found on the site
- confidence_score: a score from 0.0 to 1.0

Nothing is made up. If a site does not give an email or a person name, that field stays empty.

## Sample result

![Sample run result](docs/sample-result.svg)

I ran it on postman.com, supabase.com and vapi.ai. All three finished with success status. Full result is in output.json and output.csv.

## How it works

![How it works](docs/architecture.svg)

Files in the src folder:

- schemas.py has the data format rules.
- scraper.py opens pages with Playwright. If the browser fails, it tries a normal HTTP request.
- cleaner.py removes unwanted HTML parts and finds email ids and LinkedIn links with regex.
- extractor.py sends clean text to the LLM and checks the reply.
- search.py can search for a missing LinkedIn link if a Tavily key is given. This is optional.
- pipeline.py runs one domain at a time and writes the output files.
- main.py is the file you run from the terminal.

## Setup

You need Python 3.11 or above.

Windows:

```
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
copy .env.example .env
```

Mac or Linux:

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
cp .env.example .env
```

## Settings

Open the .env file and add your key:

```
LLM_API_KEY=your-key-here
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=openai/gpt-oss-120b
```

I used Groq for my sample run. Any service with the same OpenAI style API can work by changing the base URL and model name. Tavily key is optional.

If no key is given, the program does not crash. It still opens the sites, cleans the text, finds email ids, and marks the result as partial with a clear note.

## How to run

```
python main.py
python main.py postman.com supabase.com vapi.ai
python main.py stripe.com
```

After the run, check output.json and output.csv. The terminal also shows a small table with status, pages opened, text size, tokens, cost and confidence score for each domain.

## Tests

```
pytest -v
```

There are 17 tests. They check the data format, text cleaning, email finding and bad domain handling. Tests do not need internet.

## When a site fails

One site failing does not stop the full run. Wrong domains, timeouts, 404 pages and blocked pages are noted as failed records, and the next domain still runs.

LLM calls are tried again up to three times if there is a rate limit or a network problem. Email ids and LinkedIn links from the LLM are checked against the page text. If they were not on the site, they are removed.

Token count and a small cost value are saved for every domain, so it is easy to see how much each run used.

## Things I noticed while running it

- Supabase pages are very big. The clean text hit my 24000 character limit, so some later page text was cut. I kept the limit because sending more text costs more tokens and did not change the result much.
- Leadership names only come when the site puts them on an about or team page. Postman gave three founder names. Supabase and Vapi gave only one name each from the pages I opened. I did not guess names from outside the site.
- On my machine the browser could not go through the network proxy, so the program fell back to normal HTTP requests and still finished. On a normal network Playwright opens the pages directly.
- Groq gave a rate limit error once during my run. The retry after a short wait worked, so I kept three retries with a growing wait time.
