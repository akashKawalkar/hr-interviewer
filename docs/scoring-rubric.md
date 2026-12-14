# Scoring rubric

Built. The checks live in `backend/app/content/competencies.yaml`.

## How a score is made
- Each sub-criterion is a few yes/no checks, judged in one AI call. A passed check needs a word-for-word quote.
- Sub-criterion score = 1 + 4 × (checks passed ÷ checks asked). Code does this, not the AI.
- A check can only fail if a question for it was asked. The follow-up is told to ask for whatever is still missing.
- A question that was asked but skipped, or evidence that could not be verified, makes the suggestion Hold.
- A sub-criterion with fewer than 2 checks asked is "not assessed".
- Category score = average of its assessed sub-criteria. "Not assessed" categories are left out of the overall average.
- Never counted: grammar, accent, vocabulary, length, fillers, nervousness, enthusiasm, how much someone praises or blames themselves. Asking to repeat or clarify is never counted against anyone.

## Checks

| Category | Sub-criterion | Checks | Asked by |
|---|---|---|---|
| Communication | Clarity and structure | Answers the question asked and stays on it; gives the context before the detail; steps can be followed in order; says how it ended | Project |
| Communication | Technical/audience translation | Explains the idea in everyday words; gives an example or comparison; the simple version still matches what they said before | Explain (new) |
| Communication | Teamwork | Separates own role from others'; describes helping or relying on someone; gives others credit | Disagreement |
| Communication | Conflict resolution | States the other person's view; says what they did to resolve it; says the outcome | Disagreement |
| Communication | Active listening | Follow-up answers address what was asked; answers the pushback directly, by agreeing or giving a reason | Follow-ups |
| Motivation and learning | Genuine interest | Names something specific about the role or company; links it to their own past; has already done something about it | Why this role |
| Motivation and learning | Learning agility | Says what they did not know; how they went about it; used it on something real; changed approach when stuck | Self-taught |
| Ownership and accountability | Initiative | Started something without being asked; went beyond the assignment; got past an obstacle | Project |
| Ownership and accountability | Accountability | States own part in the problem; what they did to fix it; what they changed afterwards | Went wrong |
| Handling pressure | Stress tolerance | Took concrete steps; set priorities; told the people affected | Went wrong |
| Role fit | Technical depth | Work is relevant to the role; gives a reason for a technical choice; names a trade-off or alternative; says how they checked it worked | Project |
| Culture fit | Openness | Describes feedback or a different view; weighed it, with a reason for accepting or rejecting it; admits something they did not know or got wrong | Feedback (new) |

Culture fit covers openness only. The other company values (teamwork, ownership, learning) are already scored above, and a general "fit" judgement invites similarity bias.

## Question changes
- New, after the project: "Explain one part of that to someone who doesn't write code."
- New: "Tell me about feedback you disagreed with. What did you do?"
- Fresher set, replace the deadline question: "Tell me about a time something you were responsible for went wrong or ran late. What did you do?"
- The working-style question is no longer scored.

## What HR sees
- Order: flags, then scores with evidence, then the AI suggestion, then the HR decision. The suggestion comes after the evidence to reduce anchoring.
- Each category opens to show its checks: passed (with quote), not found (with a link to the answer), or not asked.
- "Not assessed" says why.

## HR question toggle
- Per role, not per candidate, so candidates are compared on the same questions.
- Each question shows which sub-criteria it feeds. Switching it off warns which scores will be lost.
- Applies to interviews started after the change.
- Any question can be switched off, at least one per set stays on. Switching off the salary question also stops the out-of-band salary flag, and the page says so.

## What rests on research, and what does not
Supported: same questions for everyone, past-behaviour questions, anchored scoring ([Sackett et al.](https://ink.library.smu.edu.sg/cgi/viewcontent.cgi?article=8187&context=lkcsb_research)); yes/no checks ([CheckEval](https://arxiv.org/html/2403.18771v3), preprint); separate AI calls ([essay audit](https://arxiv.org/html/2608.29517v1), preprint); reviewers tend to follow AI suggestions ([hiring experiment coverage](https://phys.org/news/2025-11-people-mirror-ai-hiring-biases.html)); culture-fit similarity bias ([Rivera](https://www.researchgate.net/publication/273590506_Hiring_as_Cultural_Matching_The_Case_of_Elite_Professional_Service_Firms)).

Design judgement, not validated: the individual checks, the score formula, equal weights, the screen order, and the recommendation thresholds. Before real hiring use, compare scores with a human scorer on real transcripts, and test that rewording an answer (plain or polished English) does not change its score.
