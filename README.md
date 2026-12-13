# HR Interviewer Agent

Runs the HR round for freshers and candidates with 0–6 years of experience. HR uploads a resume
and sends the candidate a link. The candidate fills in a short form and chats with an AI
interviewer. HR then gets a scorecard, flags with evidence and a salary band check, and makes
the final decision.

- **Screens:** Next.js and Tailwind (`frontend/`)
- **Backend:** Python and FastAPI (`backend/`). Only the backend holds keys or talks to the
  database and the AI.
- **Data:** Supabase (Postgres and file storage)
- **AI:** Gemini or Claude

## Setup

You need Python 3.12, Node.js 20.9 or newer and a free [Supabase](https://supabase.com) project.

1. **Database.** In Supabase, open the SQL editor, paste all of `schema.sql` and run it. It also
   adds example salary bands: replace them with your own.
2. **Keys.** Copy `backend/.env.example` to `backend/.env` and fill it in. Choose your AI with
   `LLM_PROVIDER` (`gemini` or `claude`) and give that provider's key. Choose any HR passcode.
3. **Backend** (Windows):

   ```
   cd backend
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   .venv\Scripts\python check_keys.py
   .venv\Scripts\python check_db.py
   .venv\Scripts\python -m uvicorn app.main:app --port 8000
   ```

   On macOS or Linux, use `.venv/bin/python` in place of `.venv\Scripts\python`.
4. **Screens**, in a second terminal:

   ```
   cd frontend
   npm install
   npm run dev
   ```

Open <http://localhost:3000>. Use `localhost`, not an IP address: the development server blocks
its scripts on other addresses.

## Using it

1. Go to <http://localhost:3000/hr> and enter your passcode.
2. Add a candidate with a resume PDF (with selectable text, up to 5 MB) and copy the interview link.
3. Open the link, give consent, fill in the form and answer the questions. A refresh is fine, but
   closing the tab ends the interview.
4. Back on the HR page, open the candidate. Review any flags, record the decision and export it.

## What the AI does and does not do

- The AI words the questions, follows up and suggests scores. Every score needs a word-for-word
  quote that code checks against the transcript.
- Code controls the order of the interview, compares salary with the band, picks the
  recommendation and blocks **Proceed** while a flag is open.
- A person reviews the flags and makes the decision.
- Questions on age, religion, marital or family status are filtered out.

Edit the questions, competencies, company profile and consent text in `backend/app/content/`.

## Limits of this demo

- The ATS export is **mocked**: it downloads a JSON file and sends nothing.
- HR access is one shared passcode.
- Use mock candidates only. Free AI tiers may use the data you send them.

## Tests

```
cd backend
.venv\Scripts\python -m pytest
```
