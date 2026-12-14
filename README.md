# HR Interviewer Agent

Runs the HR round for freshers and candidates with 0–6 years of experience. HR uploads a resume
and sends the candidate a link. The candidate fills in a short form and talks with an AI
interviewer (HR can allow typing for someone who cannot use a microphone). HR then gets a scorecard, flags with evidence and a salary band check, and makes
the final decision.

- **Screens:** Next.js and Tailwind (`frontend/`)
- **Backend:** Python and FastAPI (`backend/`). Only the backend holds keys or talks to the
  database and the AI.
- **Data:** Supabase (Postgres and file storage)
- **AI:** Gemini or Claude
- **Voice:** Kokoro (speaks, on your computer), Smart Turn (notices you have finished, on your
  computer), Silero (detects speech, in the browser), Groq Whisper (speech to text, online)

## Setup

You need Python 3.12, Node.js 20.9 or newer and a free [Supabase](https://supabase.com) project.

1. **Database.** In Supabase, open the SQL editor, paste all of `schema.sql` and run it. It also
   adds example salary bands: replace them with your own. It also creates the private storage
   for resumes and voice recordings.
2. **Keys.** Copy `backend/.env.example` to `backend/.env` and fill it in. Choose your AI with
   `LLM_PROVIDER` (`gemini` or `claude`) and give that provider's key. Choose any HR passcode. For voice, add a free
   [Groq](https://console.groq.com/keys) key as `GROQ_API_KEY`.
3. **Backend** (Windows):

   ```
   cd backend
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   .venv\Scripts\python check_keys.py
   .venv\Scripts\python check_db.py
   .venv\Scripts\python get_models.py
   .venv\Scripts\python -m uvicorn app.main:app --port 8000
   ```

   On its first start the server also prepares the audio of the fixed questions, which takes a
   few minutes; it logs `voice ready` when done.

   `get_models.py` downloads the voice models (about 130 MB) once. On macOS or Linux, use `.venv/bin/python` in place of `.venv\Scripts\python`.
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
3. Open the link, give consent, fill in the form and answer the questions. Use Chrome or Edge on
   a computer, with a microphone. A refresh is fine, but closing the tab ends the interview.
4. Back on the HR page, open the candidate. Review any flags, record the decision and export it.

## What the AI does and does not do

- The AI words the questions, follows up and suggests scores. Every score needs a word-for-word
  quote that code checks against the transcript.
- Code controls the order of the interview, compares salary with the band, picks the
  recommendation and blocks **Proceed** while a flag is open.
- A person reviews the flags and makes the decision.
- Questions on age, religion, marital or family status are filtered out.

Edit the questions, competencies, company profile, candidate FAQ (`faq.yaml`) and consent text in
`backend/app/content/`. The FAQ holds example facts for a made-up company.

On the candidate page, quotes jump to the answer in the transcript beside them, and HR can play
each recording. Before the interview the AI lists technical words from the resume, which help
speech-to-text spell them.

HR can turn the photo check on or off for each candidate (on by default). One webcam photo is
checked for who is in view, dress and setting. It is a note for HR, never part of the score.

A candidate who mentions self-harm is given a helpline (India) and offered to stop, and HR gets a
flag. This is a safety net, not a reliable detector.

## Your own voice for the interviewer

A recording placed in `backend/voice_lines/` is played instead of the generated voice. The file
name comes from the exact sentence; `app.voice.tts.line_file` gives it.

## Limits of this demo

- Voice needs a quiet room: other voices nearby cannot be told apart from the candidate's.
- Chrome and Edge only.
- The voice is generated on your computer. Fixed questions are prepared in advance; a slow
  computer still pauses before follow-ups.
- Kokoro's text processing uses `phonemizer` and `espeak-ng`, which are GPL-3. Check this before
  shipping the product to others.
- The ATS export is **mocked**: it downloads a JSON file and sends nothing.
- HR access is one shared passcode.
- Use mock candidates only. Free AI tiers may use the data you send them.

## Tests

```
cd backend
.venv\Scripts\python -m pytest
```
