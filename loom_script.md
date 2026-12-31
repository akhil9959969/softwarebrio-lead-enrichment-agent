Loom script, 2 to 3 minutes. Speak slowly in simple English. Show the screen as written below each part.

Part 1, about 20 seconds
Show the GitHub repo page.
Say: Hello, I am Javvaji Akhil Kumar. This is my project for the SoftwareBrio AI Engineer Intern assignment. It takes company domains, opens their websites, and collects company details in a fixed format.

Part 2, about 35 seconds
Show the README, then the src folder.
Say: The code is split into small files. The scraper opens pages with Playwright, so JavaScript pages also load. It checks the home page and pages like about, team, company, contact and pricing. The cleaner removes scripts, styles and menu text. Only clean text goes to the LLM, not full HTML. The reply is checked with Pydantic, so wrong format data does not pass.

Part 3, about 40 seconds
Show the terminal and run: python main.py postman.com supabase.com vapi.ai
Say: Now I am running it on the three given domains, Postman, Supabase and Vapi. Each domain runs on its own. If one site fails, the other two still finish. In this table you can see pages opened, clean text size, tokens used, small cost value, and confidence score.

Part 4, about 45 seconds
Show output.json slowly, then output.csv.
Say: This is the final output. All three domains show success. For Postman, it found contact emails and names like CEO Abhinav Asthana from the about page. Supabase and Vapi also gave contact emails and key people from their own pages. Confidence scores are 0.93, 0.85 and 0.90. Nothing is made up. If a site does not give a detail, that field stays empty. The same result is also saved as a CSV file.

Part 5, about 25 seconds
Show the tests folder. Run pytest if time is there.
Say: I also wrote tests for the data format, the cleaner, and bad domains. A wrong domain or a blocked site becomes a failed record. It does not crash the full run. Thank you for watching. I can explain any part of this project.
