"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";

import { api, errorText } from "@/lib/api";

type Candidate = {
  id: string;
  name: string;
  email: string;
  status: string;
  form_submitted: boolean;
  token: string;
  recommendation: string | null;
  hold_reasons: string[];
  decision: string | null;
  open_flags: number;
  allow_typing: boolean;
  photo_check: boolean;
  photo_concern: boolean;
};

// The passcode is remembered only in this browser tab.
const STORED = "hrPasscode";

const field = "mt-1 w-full rounded border border-zinc-300 px-3 py-2";
const button = "rounded bg-zinc-900 px-4 py-2 text-white disabled:opacity-50";

const finished = (c: Candidate) => c.status === "completed" || c.status === "abandoned";
// HR's decision, or the AI's recommendation while there is none.
const outcome = (c: Candidate) => c.decision ?? c.recommendation;

const FILTERS: [string, (c: Candidate) => boolean][] = [
  ["All", () => true],
  ["Needs review", (c) => c.open_flags > 0 || (finished(c) && !c.decision)],
  ["Flagged", (c) => c.open_flags > 0],
  ["Proceed", (c) => outcome(c) === "proceed"],
  ["Hold", (c) => outcome(c) === "hold"],
  ["Reject", (c) => outcome(c) === "reject"],
];

const fetchCandidates = (code: string) =>
  api<Candidate[]>("/api/hr/candidates", { headers: { "X-HR-Passcode": code } });

export default function HrPage() {
  const [passcode, setPasscode] = useState("");
  const [candidates, setCandidates] = useState<Candidate[] | null>(null); // null: not signed in
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState("");
  const [scoring, setScoring] = useState(""); // id of the candidate being scored
  const [filter, setFilter] = useState("All");
  const [search, setSearch] = useState("");

  function show(code: string, rows: Candidate[]) {
    sessionStorage.setItem(STORED, code);
    setPasscode(code);
    setCandidates(rows);
  }

  // Stay signed in after a refresh.
  useEffect(() => {
    const saved = sessionStorage.getItem(STORED);
    if (!saved) return;
    fetchCandidates(saved)
      .then((rows) => {
        setPasscode(saved);
        setCandidates(rows);
      })
      .catch((e) => setError(errorText(e)));
  }, []);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    const code = String(new FormData(event.currentTarget).get("passcode"));
    await fetchCandidates(code)
      .then((rows) => show(code, rows))
      .catch((e) => setError(errorText(e)));
  }

  async function addCandidate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    setError("");
    setBusy(true);
    try {
      await api("/api/hr/candidates", {
        method: "POST",
        headers: { "X-HR-Passcode": passcode },
        body: new FormData(form),
      });
      form.reset();
      show(passcode, await fetchCandidates(passcode));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  async function score(id: string) {
    setError("");
    setScoring(id);
    try {
      await api(`/api/hr/candidates/${id}/scorecard`, {
        method: "POST",
        headers: { "X-HR-Passcode": passcode },
      });
      show(passcode, await fetchCandidates(passcode));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setScoring("");
    }
  }

  async function allowTyping(id: string, allowed: boolean) {
    setError("");
    try {
      await api(`/api/hr/candidates/${id}/typing`, {
        method: "POST",
        headers: { "X-HR-Passcode": passcode, "Content-Type": "application/json" },
        body: JSON.stringify({ allowed }),
      });
      show(passcode, await fetchCandidates(passcode));
    } catch (e) {
      setError(errorText(e));
    }
  }

  async function requirePhoto(id: string, required: boolean) {
    setError("");
    try {
      await api(`/api/hr/candidates/${id}/photo-check`, {
        method: "POST",
        headers: { "X-HR-Passcode": passcode, "Content-Type": "application/json" },
        body: JSON.stringify({ required }),
      });
      show(passcode, await fetchCandidates(passcode));
    } catch (e) {
      setError(errorText(e));
    }
  }

  async function copyLink(token: string) {
    const link = `${window.location.origin}/interview/${token}`;
    try {
      await navigator.clipboard.writeText(link);
      setCopied(token);
    } catch {
      window.prompt("Copy this link:", link);
    }
  }

  const alert = error && (
    <p role="alert" className="mt-4 rounded border border-red-300 bg-red-50 p-3">
      {error}
    </p>
  );

  if (candidates === null) {
    return (
      <main className="mx-auto w-full max-w-sm px-6 py-16">
        <h1 className="text-2xl font-semibold">HR sign in</h1>
        <form onSubmit={signIn} className="mt-6 space-y-4">
          <label className="block">
            Passcode
            <input name="passcode" type="password" required autoFocus className={field} />
          </label>
          <button className={button}>Sign in</button>
        </form>
        {alert}
      </main>
    );
  }

  const decided = candidates.filter((c) => c.decision);
  const passed = decided.filter((c) => c.decision === "proceed").length;

  const wanted = search.trim().toLowerCase();
  const found = candidates.filter((c) => `${c.name} ${c.email}`.toLowerCase().includes(wanted));
  const matches = FILTERS.find(([label]) => label === filter)?.[1] ?? (() => true);
  const shown = found.filter(matches);

  return (
    <main className="mx-auto w-full max-w-2xl px-6 py-12">
      <h1 className="text-2xl font-semibold">Candidates</h1>
      <p className="mt-2">
        Pass-through to final round:{" "}
        {decided.length
          ? `${Math.round((100 * passed) / decided.length)}% (${passed} of ${decided.length} decided)`
          : "no decisions yet"}
      </p>
      <Link href="/hr/salary" className="underline">
        Salary band check
      </Link>

      <form onSubmit={addCandidate} className="mt-6 space-y-4 rounded border border-zinc-200 p-4">
        <h2 className="font-semibold">Add a candidate</h2>
        <label className="block">
          Name
          <input name="name" required maxLength={100} className={field} />
        </label>
        <label className="block">
          Email
          <input name="email" type="email" required maxLength={200} className={field} />
        </label>
        <label className="block">
          Resume (PDF, up to 5 MB)
          <input
            name="resume"
            type="file"
            accept="application/pdf"
            required
            className={field}
          />
        </label>
        <button disabled={busy} className={button}>
          {busy ? "Uploading…" : "Add candidate"}
        </button>
      </form>
      {alert}

      <input
        type="search"
        aria-label="Search candidates"
        placeholder="Search by name or email"
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        className="mt-8 w-full rounded border border-zinc-300 px-3 py-2"
      />
      <div className="mt-3 flex flex-wrap gap-2">
        {FILTERS.map(([label, test]) => (
          <button
            key={label}
            onClick={() => setFilter(label)}
            aria-pressed={filter === label}
            className={`rounded-full border px-3 py-1 text-sm ${
              filter === label ? "border-zinc-900 bg-zinc-900 text-white" : "border-zinc-300"
            }`}
          >
            {label} {found.filter(test).length}
          </button>
        ))}
      </div>
      <p className="mt-2 text-sm text-zinc-500">
        Proceed, Hold and Reject show HR&apos;s decision, or the AI&apos;s recommendation if there is
        none yet.
      </p>

      <ul className="mt-2 divide-y divide-zinc-200">
        {shown.map((c) => (
          <li key={c.id} className="flex items-center justify-between gap-4 py-3">
            <div>
              <Link href={`/hr/candidates/${c.id}`} className="font-medium underline">
                {c.name}
              </Link>
              <p className="text-sm text-zinc-500">
                {c.email} ·{" "}
                {c.status === "abandoned" ? "ended early" : c.status.replace("_", " ")}
                {c.form_submitted && " · form filled"}
              </p>
              {c.recommendation && (
                <p className="text-sm">
                  AI recommends: <span className="font-medium capitalize">{c.recommendation}</span>
                </p>
              )}
              {c.hold_reasons.map((reason) => (
                <p key={reason} className="text-sm text-amber-700">
                  {reason}
                </p>
              ))}
              {c.decision && (
                <p className="text-sm">
                  Decision: <span className="font-medium capitalize">{c.decision}</span>
                </p>
              )}
              {c.open_flags > 0 && (
                <p className="text-sm text-red-700">
                  {c.open_flags} {c.open_flags === 1 ? "flag" : "flags"} to review
                </p>
              )}
              {(c.status === "invited" || c.status === "in_progress") && (
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={c.allow_typing}
                    onChange={(e) => allowTyping(c.id, e.target.checked)}
                  />
                  Allow typing (only if they cannot use a microphone)
                </label>
              )}
              {c.status === "invited" && (
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={c.photo_check}
                    onChange={(e) => requirePhoto(c.id, e.target.checked)}
                  />
                  Photo check before the interview
                </label>
              )}
              {c.photo_concern && <p className="text-sm text-amber-700">Photo check: take a look</p>}
              {!c.recommendation && c.status !== "invited" && (
                <button
                  onClick={() => score(c.id)}
                  disabled={scoring !== ""}
                  className="text-sm underline disabled:opacity-50"
                >
                  {scoring === c.id ? "Scoring…" : "Generate scorecard"}
                </button>
              )}
            </div>
            <button onClick={() => copyLink(c.token)} className="shrink-0 underline">
              {copied === c.token ? "Copied" : "Copy interview link"}
            </button>
          </li>
        ))}
      </ul>
      {candidates.length === 0 && <p className="text-zinc-500">No candidates yet.</p>}
      {candidates.length > 0 && shown.length === 0 && (
        <p className="mt-2 text-zinc-500">No candidates match.</p>
      )}
    </main>
  );
}
