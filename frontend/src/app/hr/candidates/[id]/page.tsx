"use client";

import Link from "next/link";
import { use, useCallback, useEffect, useState } from "react";

import { api, errorText } from "@/lib/api";
import { hrHeaders, rupees } from "@/lib/hr";

import { Photo, type PhotoResult } from "./photo";
import { ReviewForm } from "./review";

type Score = {
  id: string;
  name: string;
  score: number | null;
  quote: string;
  reason: string;
  message_id: number | null;
  unverified?: boolean; // missing on older scorecards
};

type Notes = {
  name: string;
  email: string;
  role: string;
  has_resume: boolean;
  status: string;
  can_decide: boolean;
  ended: string | null;
  photo: PhotoResult | null;
  candidate_questions: {
    message_id: number;
    topic: string;
    text: string;
    needs_reply?: boolean; // missing on older interviews
  }[];
  decision: {
    final_decision: string;
    decided_by: string;
    decision_note: string;
    decided_at: string;
  } | null;
  form: {
    experience_years: number;
    current_ctc: number;
    expected_ctc: number;
    notice_period_days: number;
    current_location: string;
    open_to_relocate: string;
  } | null;
  stated: { current_ctc: number | null; expected_ctc: number | null };
  verify_answers: { question: string; answer: string; message_id: number }[];
  scorecard: {
    recommendation: string;
    average: number | null;
    summary: string;
    incomplete: boolean;
    hold_reasons?: string[]; // missing on older scorecards
    scores: Score[];
  } | null;
  can_score: boolean;
  impressions: {
    trait: string;
    confidence: string;
    examples: { quote: string; note: string; message_id: number }[];
  }[];
  flags: {
    id: number;
    type: string;
    evidence: string;
    status: string;
    message_id: number | null;
    decided_by: string | null;
    decision_note: string | null;
  }[];
  messages: {
    id: number;
    sender: "agent" | "candidate";
    content: string;
    response_ms: number | null;
    first_key_ms: number | null;
    think_seconds: number | null;
    spoken: boolean;
  }[];
};

const card = "mt-6 rounded border border-zinc-200 p-4";
const muted = "text-sm text-zinc-500";

const seconds = (ms: number) => `${Math.round(ms / 1000)} s`;
const words = (text: string) => text.replaceAll("_", " ");

// A salary flag asks about the figure; an evasive flag asks whether it is a real concern.
const flagLabels = (type: string) =>
  type === "salary_out_of_band"
    ? { approved: "Approve figure", rejected: "Reject figure", after: ["approved", "rejected"] }
    : { approved: "Confirm flag", rejected: "Dismiss flag", after: ["confirmed", "dismissed"] };

function flagState(type: string, status: string) {
  if (status === "open") return "open";
  return flagLabels(type).after[status === "approved" ? 0 : 1];
}

function flagChoices(type: string) {
  const { approved, rejected } = flagLabels(type);
  return [
    { value: "approved", label: approved },
    { value: "rejected", label: rejected },
  ];
}

/** A quote that jumps to the answer it came from. */
function Quote({ text, message }: { text: string; message: number | null }) {
  return (
    <a href={`#m${message}`} className="italic underline decoration-zinc-300">
      “{text}”
    </a>
  );
}

export default function CandidatePage({ params }: PageProps<"/hr/candidates/[id]">) {
  const { id } = use(params);
  const url = `/api/hr/candidates/${encodeURIComponent(id)}`;
  const [notes, setNotes] = useState<Notes | null>(null);
  const [error, setError] = useState("");
  const [scoring, setScoring] = useState(false);

  const load = useCallback(
    () =>
      // Wrapped in a promise so that a missing passcode is shown like any other error.
      Promise.resolve()
        .then(() => api<Notes>(url, { headers: hrHeaders() }))
        .then(setNotes)
        .catch((e) => setError(errorText(e))),
    [url],
  );

  useEffect(() => {
    load();
  }, [load]);

  async function score() {
    setError("");
    setScoring(true);
    try {
      await api(`${url}/scorecard`, { method: "POST", headers: hrHeaders() });
      await load();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setScoring(false);
    }
  }

  // The file needs the passcode header, so it cannot be a plain link.
  async function openResume() {
    setError("");
    try {
      const response = await fetch(`${url}/resume`, { headers: hrHeaders() });
      if (!response.ok) throw new Error("Could not open the resume.");
      const file = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = file;
      link.download = `${notes?.name ?? "candidate"} resume.pdf`;
      link.click();
      URL.revokeObjectURL(file);
    } catch (e) {
      setError(errorText(e));
    }
  }

  // Downloads the record that a real applicant tracking system would be sent.
  async function exportToAts() {
    setError("");
    try {
      const record = await api(`${url}/ats`, { headers: hrHeaders() });
      const file = URL.createObjectURL(
        new Blob([JSON.stringify(record, null, 2)], { type: "application/json" }),
      );
      const link = document.createElement("a");
      link.href = file;
      link.download = `${notes?.name ?? "candidate"} ATS record.json`;
      link.click();
      URL.revokeObjectURL(file);
    } catch (e) {
      setError(errorText(e));
    }
  }

  const back = (
    <Link href="/hr" className="underline">
      ← All candidates
    </Link>
  );
  const alert = error && (
    <p role="alert" className="mt-4 rounded border border-red-300 bg-red-50 p-3">
      {error}
    </p>
  );

  if (!notes) {
    return (
      <main className="mx-auto w-full max-w-3xl px-6 py-12">
        {back}
        {alert || <p className="mt-6 text-zinc-500">Loading…</p>}
      </main>
    );
  }

  const { scorecard, form, stated, decision } = notes;
  const openFlags = notes.flags.filter((f) => f.status === "open").length;

  return (
    <main className="mx-auto w-full max-w-3xl px-6 py-12">
      {back}
      <h1 className="mt-4 text-2xl font-semibold">{notes.name}</h1>
      <p className={muted}>
        {notes.email} · {notes.role} ·{" "}
        {notes.ended === "no_response"
          ? "ended: no response"
          : notes.ended === "stopped"
            ? "stopped early at the candidate's request"
            : words(notes.status)}
      </p>
      {notes.has_resume && (
        <button onClick={openResume} className="mt-1 underline">
          Download resume
        </button>
      )}
      {alert}

      <section className={card}>
        <h2 className="font-semibold">AI recommendation</h2>
        {scorecard ? (
          <>
            <p className="mt-2 text-xl capitalize">
              {scorecard.recommendation}
              <span className={`ml-2 ${muted}`}>
                average {scorecard.average ?? "—"} out of 5
                {scorecard.incomplete && " · interview incomplete"}
              </span>
            </p>
            {scorecard.hold_reasons && scorecard.hold_reasons.length > 0 && (
              <ul className="mt-2 flex flex-wrap gap-2 text-sm">
                {scorecard.hold_reasons.map((reason) => (
                  <li key={reason} className="rounded border border-amber-300 bg-amber-50 px-2 py-1">
                    {reason}
                  </li>
                ))}
              </ul>
            )}
            {scorecard.summary && (
              <>
                <p className="mt-3">{scorecard.summary}</p>
                <p className={muted}>Summary written by AI. Check it against the transcript.</p>
              </>
            )}
          </>
        ) : (
          <p className="mt-2">No scorecard yet.</p>
        )}
        {notes.can_score && (
          <button onClick={score} disabled={scoring} className="mt-2 underline disabled:opacity-50">
            {scoring ? "Scoring…" : scorecard ? "Score again" : "Generate scorecard"}
          </button>
        )}
      </section>

      <section className={card}>
        <h2 className="font-semibold">Flags</h2>
        {notes.flags.length === 0 && <p className="mt-2">None.</p>}
        {notes.flags.map((flag) => (
          <div key={flag.id} className="mt-3 rounded border border-amber-300 bg-amber-50 p-3">
            <p className="font-medium capitalize">
              {words(flag.type)} · {flagState(flag.type, flag.status)}
            </p>
            <p>{flag.evidence}</p>
            {flag.message_id && (
              <a href={`#m${flag.message_id}`} className="text-sm underline">
                See the answer
              </a>
            )}
            {flag.status === "open" ? (
              <ReviewForm
                url={`${url}/flags/${flag.id}`}
                name="status"
                choices={flagChoices(flag.type)}
                onSaved={load}
              />
            ) : (
              <p className={muted}>
                {flag.decided_by}: {flag.decision_note}
              </p>
            )}
          </div>
        ))}
      </section>

      <section className={card}>
        <h2 className="font-semibold">Final decision</h2>
        {decision ? (
          <>
            <p className="mt-2 text-xl capitalize">{decision.final_decision}</p>
            <p className={muted}>
              {decision.decided_by}, {new Date(decision.decided_at).toLocaleString()}
            </p>
            <p>{decision.decision_note}</p>
            <button onClick={exportToAts} className="mt-2 underline">
              Export to ATS (mock)
            </button>
          </>
        ) : (
          <p className="mt-2">Not decided yet.</p>
        )}
        {notes.can_decide ? (
          <>
            {openFlags > 0 && (
              <p className="mt-2 text-red-700">
                Proceed is blocked until the open flags are reviewed ({openFlags}).
              </p>
            )}
            <ReviewForm
              url={`${url}/decision`}
              name="decision"
              choices={[
                { value: "proceed", label: "proceed", disabled: openFlags > 0 },
                { value: "hold", label: "hold" },
                { value: "reject", label: "reject" },
              ]}
              onSaved={load}
            />
          </>
        ) : (
          <p className={muted}>A decision can be recorded once the interview has ended.</p>
        )}
      </section>

      {scorecard && (
        <section className={card}>
          <h2 className="font-semibold">Scores</h2>
          <ul className="divide-y divide-zinc-200">
            {scorecard.scores.map((s) => (
              <li key={s.id} className="py-3">
                <p className="flex justify-between gap-4 font-medium">
                  {s.name}
                  <span>
                    {s.score !== null
                      ? `${s.score} / 5`
                      : s.unverified
                        ? "Could not be verified"
                        : "Not enough evidence"}
                  </span>
                </p>
                {s.score !== null && (
                  <>
                    <Quote text={s.quote} message={s.message_id} />
                    <p className={muted}>{s.reason}</p>
                  </>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {notes.photo && (
        <section className={card}>
          <h2 className="font-semibold">Photo check</h2>
          <Photo url={url} result={notes.photo} />
        </section>
      )}

      <section className={card}>
        <h2 className="font-semibold">Form and interview</h2>
        {form ? (
          <>
            <table className="mt-2 w-full text-left">
              <thead className={muted}>
                <tr>
                  <th className="font-normal"></th>
                  <th className="font-normal">Form</th>
                  <th className="font-normal">Interview</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th className="font-normal">Current salary</th>
                  <td>{rupees(form.current_ctc)}</td>
                  <td>{rupees(stated.current_ctc)}</td>
                </tr>
                <tr>
                  <th className="font-normal">Expected salary</th>
                  <td>{rupees(form.expected_ctc)}</td>
                  <td>{rupees(stated.expected_ctc)}</td>
                </tr>
              </tbody>
            </table>
            <p className="mt-3">
              Experience: {form.experience_years} years · Notice period: {form.notice_period_days}{" "}
              days · Location: {form.current_location} · Open to relocate: {form.open_to_relocate}
            </p>
          </>
        ) : (
          <p className="mt-2">The form has not been filled in.</p>
        )}
        {notes.verify_answers.map((a) => (
          <div key={a.message_id} className="mt-3">
            <p className={muted}>{a.question}</p>
            <Quote text={a.answer} message={a.message_id} />
          </div>
        ))}
      </section>

      {notes.candidate_questions.length > 0 && (
        <section className={card}>
          <h2 className="font-semibold">Questions the candidate asked</h2>
          {notes.candidate_questions.map((q) => (
            <p key={q.message_id} className="mt-2">
              <Quote text={q.text} message={q.message_id} />{" "}
              <span className={muted}>({words(q.topic)})</span>
              {q.needs_reply && (
                <span className="ml-2 rounded border border-amber-300 bg-amber-50 px-2 text-sm">
                  needs a reply
                </span>
              )}
            </p>
          ))}
        </section>
      )}

      <section className={card}>
        <h2 className="font-semibold">Impressions</h2>
        <p className={muted}>Behaviour noted in answers. These do not change the scores.</p>
        {notes.impressions.length === 0 && <p className="mt-2">None.</p>}
        {notes.impressions.map((i) => (
          <div key={i.trait} className="mt-3">
            <p className="font-medium capitalize">
              {words(i.trait)} <span className={muted}>({i.confidence} confidence)</span>
            </p>
            {i.examples.map((e, index) => (
              <p key={index}>
                {e.note} <Quote text={e.quote} message={e.message_id} />
              </p>
            ))}
          </div>
        ))}
      </section>

      <section className={card}>
        <h2 className="font-semibold">Transcript</h2>
        <p className={muted}>Response times are shown for context and are not scored.</p>
        {notes.messages.map((m) => (
          <div
            key={m.id}
            id={`m${m.id}`}
            className={`mt-3 rounded p-3 target:ring-2 target:ring-amber-400 ${
              m.sender === "candidate" ? "bg-zinc-100" : ""
            }`}
          >
            <p className={muted}>
              {m.sender === "candidate" ? notes.name : "Interviewer"}
              {m.response_ms !== null && ` · answered in ${seconds(m.response_ms)}`}
              {m.first_key_ms !== null && `, started ${m.spoken ? "speaking" : "typing"} after ${seconds(m.first_key_ms)}`}
            </p>
            <p className="whitespace-pre-wrap">{m.content}</p>
          </div>
        ))}
      </section>
    </main>
  );
}
