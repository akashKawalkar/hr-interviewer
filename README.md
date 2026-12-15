# HR Interviewer Agent

**Live demo:** <https://hr-interviewer-three.vercel.app/> (HR pages need a passcode)

Runs the HR round for freshers and candidates with 0–6 years of experience. HR uploads a resume
and sends the candidate a link. The candidate fills in a short form and talks with an AI
interviewer (HR can allow typing for someone who cannot use a microphone). HR then gets a scorecard, flags with evidence and a salary band check, and makes
the final decision.

- **Screens:** Next.js and Tailwind (`frontend/`)
- **Backend:** Python and FastAPI (`backend/`). Only the backend holds keys or talks to the
  database and the AI.
- **Data:** Supabase (Postgres and file storage)
- **AI:** Gemini or Claude. With Gemini and a Groq key, Groq writes a live reply when Gemini fails
  or takes over 10 seconds; scoring stays on Gemini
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
2. To interview for another role, add it on the **Jobs** page first.
   Then add a candidate with a resume PDF (with selectable text, up to 5 MB) and copy the interview link.
3. Open the link, give consent, fill in the form and answer the questions. Use Chrome or Edge on
   a computer, with a microphone. A refresh is fine, but closing the tab ends the interview.
4. Back on the HR page, open the candidate. Review any flags, record the decision and export it.

**Delete** on a candidate's card removes them for good: resume, answers, recordings, photo and
scorecard.

## What the AI does and does not do

- The AI words the questions and follows up. To score, it answers yes/no checks, and each yes
  needs a word-for-word quote that code checks against the transcript. Code turns the checks
  into scores (see `docs/scoring-rubric.md`).
- Code controls the order of the interview, compares salary with the band, picks the
  recommendation and blocks **Proceed** while a flag is open.
- A person reviews the flags and makes the decision.
- Questions on age, religion, marital or family status are filtered out.

Edit the questions, competencies, company profile, candidate FAQ (`faq.yaml`) and consent text in
`backend/app/content/`. The FAQ holds example facts for a made-up company.

### Jobs

The app comes with one job, **AI Engineer** (`company.yaml`). On the **Jobs** page HR adds others,
such as Full Stack Engineer, with a few lines on the work and a salary band for each level. Each
job has its own templates, and the interview, scoring and band check follow the candidate's job.
The questions and scoring criteria are shared and were written with engineering roles in mind: for
a different kind of role, make a template with your own questions. A job cannot yet be renamed or
deleted. If you set the database up before jobs, run `schema.sql` again.

On the candidate page, quotes jump to the answer in the transcript beside them, and HR can play
each recording.

### Templates

A template decides which questions an interview asks. Two come with the app: **Quick** (about 10
minutes, the default) and **Full** (about 20). On the **Templates** page HR can copy one, tick
questions from the bank, write their own, and add **themes**: topics the AI turns into a question
for each candidate from their resume, before the interview starts. HR picks the default, or a
template for one candidate when adding them. What a template does not cover is shown as not
assessed. If you set the database up before templates, run `schema.sql` again.

### Misheard words

After the interview the candidate has three minutes to correct words that were heard wrong. The
AI judges each change against the question and answer. Believable ones are applied before
scoring; the others are not applied, and are flagged for HR. The AI cannot hear the audio, so a
wrong change that sounds like the original can get through: HR can see every change and play the
recording. If the candidate leaves without sending, the answers are scored as heard.

Speech-to-text reads only a short hint, so it is given the core AI terms
(`backend/app/content/terms.yaml`) first, then words listed from the resume when HR uploads it,
then words listed once from the company content.

Scoring makes up to 13 AI calls for each interview, which matters on a free tier.

HR can turn the photo check on or off for each candidate (on by default). One webcam photo is
checked for who is in view, dress and setting. It is a note for HR, never part of the score.

A candidate who mentions self-harm is given a helpline (India) and offered to stop, and HR gets a
flag. This is a safety net, not a reliable detector.

## How answers were delivered

For each longer spoken answer, the candidate page shows the delay before it started, long pauses,
speaking pace and pitch, and notes where they differ clearly from the candidate's own first two
answers. It is for HR to listen and judge: nothing is scored, and no emotion or confidence is
inferred. Treat it with care:

- Research links these cues to how speakers are **perceived**, not to how they do the job.
- The limits for a "clear change" are our own starting values, not validated.
- Loudness is left out, because the browser adjusts the microphone's volume by itself.
- A bad connection, background noise or a speech difficulty can all change these figures.

Pitch is measured with [openSMILE](https://github.com/audeering/opensmile-python), installed by
`requirements.txt`. Its free licence does not cover commercial products: buy a licence from
audEERING or remove it before selling this. Without it the other measures still work.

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

## Next steps

- **Role-specific scoring:** every job is scored on the same competencies. Each could have its own
  question bank and criteria.

## Deployment

The screens run on Vercel and the backend on an Ubuntu server, because the voice models need a
program that keeps running. Run `schema.sql` in Supabase first.

1. **Server.** Start an Ubuntu 24.04 server with at least 4 GB of memory and open ports 22, 80 and
   443. On it:

   ```
   git clone <this repository> hr-interviewer
   cd hr-interviewer
   cp backend/.env.example backend/.env
   nano backend/.env
   bash deploy/setup-server.sh
   ```

   The script prints the backend's HTTPS address. Use a long HR passcode: the site is public.
2. **Screens.** In Vercel, import the repository, set the root directory to `frontend`, add the
   environment variable `BACKEND_URL` with that address, and deploy.

The address is made from the server's IP address. If the server is stopped and started, the IP
changes: run the script again and update `BACKEND_URL`, or give the server a fixed IP.

## Tests

```
cd backend
.venv\Scripts\python -m pytest
```
