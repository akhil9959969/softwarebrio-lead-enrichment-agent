# Loom Walkthrough Script (2 to 3 minutes)

Record after the final LLM-key run so the status shows success. Speak
slowly, simple English. Total words are about 320, which is roughly
2 minutes 30 seconds.

## 0:00 to 0:20 — Introduction

Show: GitHub repository home page.

Say: "Hello, I am Javvaji Akhil Kumar. This is my Autonomous Lead
Enrichment Agent for the SoftwareBrio AI Engineer Intern assignment.
It takes company domains, crawls their websites, and extracts structured
lead data using an LLM."

## 0:20 to 0:55 — Architecture

Show: README architecture diagram, then the src folder.

Say: "The code is modular. The scraper uses Playwright headless Chromium
to load JavaScript pages, and it discovers about, team, company, contact,
and pricing pages. The cleaner removes scripts, styles, and navigation,
and converts HTML to small clean markdown, so raw HTML never goes to the
LLM. The extractor uses structured output with Pydantic validation, so
the data always matches the required schema."

## 0:55 to 1:35 — Run it live

Show: terminal. Type the command and run it.

```bash
python main.py postman.com supabase.com vapi.ai
```

Say: "Now I run it on the three test domains: Postman, Supabase, and
Vapi. Each domain is isolated, so if one site fails, the others still
finish. You can see the summary table with pages crawled, cleaned
characters, tokens, estimated cost, and confidence score."

## 1:35 to 2:20 — Output

Show: output.json, scroll slowly. Then output.csv quickly.

Say: "Here is the output. For Postman, it found the overview, the target
audience, contact emails like help and info at postman.com, and CEO
Abhinav Asthana from the about page. For Supabase and Vapi, it found
contact emails and confidence scores of 0.8. Nothing is invented. If a
company does not publish leadership or emails, the field stays empty.
The same data is also saved as CSV."

## 2:20 to 2:45 — Error handling and closing

Show: tests folder, run pytest quickly if time permits.

Say: "I also wrote offline tests for the schema, the cleaner, and
pipeline resilience. Invalid domains and blocked sites become failed
records, they never crash the run. Thank you for watching. I am happy
to explain any part in detail."
