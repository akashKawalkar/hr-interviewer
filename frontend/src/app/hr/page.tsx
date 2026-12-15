"use client";

import Link from "next/link";
import { FormEvent, useEffect, useRef, useState } from "react";

import { api, errorText } from "@/lib/api";

type Candidate = {
  id: string;
  name: string;
  email: string;
  role: string;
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

const button = "btn";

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
  const popup = useRef<HTMLDialogElement>(null); // add a candidate
  const [addError, setAddError] = useState("");
  const [templates, setTemplates] = useState<{ id: string; name: string }[]>([]);
  const [defaultTemplate, setDefaultTemplate] = useState("");
  const [jobs, setJobs] = useState<{ name: string }[] | null>(null); // null: loading or failed
  const [jobsError, setJobsError] = useState("");
  const [job, setJob] = useState(""); // empty: the one that comes with the app
  const templatesAsked = useRef(0); // only the latest reply is used

  /** The chosen job's templates. Without the list, the default template is used. */
  function loadTemplates(name: string) {
    const asked = ++templatesAsked.current;
    setTemplates([]);
    api<{ default: string; templates: { id: string; name: string }[] }>(
      `/api/hr/templates?job=${encodeURIComponent(name)}`,
      { headers: { "X-HR-Passcode": passcode } },
    )
      .then((loaded) => {
        if (asked !== templatesAsked.current) return;
        setTemplates(loaded.templates);
        setDefaultTemplate(loaded.default);
      })
      .catch(() => asked === templatesAsked.current && setTemplates([]));
  }

  /** A candidate is never added without the job list, or they could get the wrong job. */
  function loadJobs() {
    setJobs(null);
    setJobsError("");
    api<{ jobs: { name: string }[] }>("/api/hr/jobs", {
      headers: { "X-HR-Passcode": passcode },
    })
      .then((loaded) => {
        setJobs(loaded.jobs);
        if (!loaded.jobs.slice(1).some((j) => j.name === job)) {
          setJob(""); // the one chosen before is gone
          loadTemplates("");
        }
      })
      .catch((e) => setJobsError(`Could not load the jobs. ${errorText(e)}`));
  }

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
    setAddError("");
    setBusy(true);
    try {
      await api("/api/hr/candidates", {
        method: "POST",
        headers: { "X-HR-Passcode": passcode },
        body: new FormData(form),
      });
      form.reset();
      setJob("");
      popup.current?.close();
      // The dialog is closed now, so a failure from here on is shown on the page.
      try {
        show(passcode, await fetchCandidates(passcode));
      } catch (e) {
        setError(`The candidate was added, but the list did not refresh. ${errorText(e)}`);
      }
    } catch (e) {
      setAddError(errorText(e));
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

  async function remove(c: Candidate) {
    const warning = `Delete ${c.name}? Their resume, answers, recordings, photo and scorecard are removed for good.`;
    if (!window.confirm(warning)) return;
    setError("");
    try {
      await api(`/api/hr/candidates/${c.id}`, {
        method: "DELETE",
        headers: { "X-HR-Passcode": passcode },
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
    <p role="alert" className="mt-4 alert">
      {error}
    </p>
  );

  if (candidates === null) {
    return (
      <main className="flex min-h-dvh items-center justify-center p-6">
        <form onSubmit={signIn} className="card w-full max-w-xs space-y-4 p-6 text-center">
          <h1 className="text-2xl font-semibold">HR sign in</h1>
          <input
            name="passcode"
            type="password"
            aria-label="Passcode"
            placeholder="Passcode"
            required
            autoFocus
            className="field text-center"
          />
          <button className={`${button} w-full`}>Sign in</button>
          {alert}
        </form>
      </main>
    );
  }

  const decided = candidates.filter((c) => c.decision);
  const passed = decided.filter((c) => c.decision === "proceed").length;

  const wanted = search.trim().toLowerCase();
  const found = candidates.filter((c) => `${c.name} ${c.email} ${c.role}`.toLowerCase().includes(wanted));
  const matches = FILTERS.find(([label]) => label === filter)?.[1] ?? (() => true);
  const shown = found.filter(matches);

  return (
    <main className="mx-auto w-full max-w-6xl px-6 py-12">
      <header className="flex items-center gap-4">
        <button
          onClick={() => {
            setAddError("");
            popup.current?.showModal();
            loadTemplates(job);
            loadJobs();
          }}
          aria-label="Add a candidate"
          title="Add a candidate"
          className="btn flex h-11 w-11 shrink-0 items-center justify-center p-0 text-2xl leading-none"
        >
          +
        </button>
        <div>
          <h1 className="text-2xl font-semibold">Candidates</h1>
          <p className="text-sm text-muted">
            Pass-through to final round:{" "}
            {decided.length
              ? `${Math.round((100 * passed) / decided.length)}% (${passed} of ${decided.length} decided)`
              : "no decisions yet"}
          </p>
        </div>
        <Link href="/hr/jobs" className="btn-plain ml-auto text-sm">
          Jobs
        </Link>
        <Link href="/hr/templates" className="btn-plain text-sm">
          Templates
        </Link>
        <Link href="/hr/salary" className="btn-plain text-sm">
          Salary band check
        </Link>
      </header>

      <dialog
        ref={popup}
        aria-labelledby="add-title"
        className="card m-auto w-full max-w-md p-6 text-ink backdrop:bg-black/60"
      >
        <form onSubmit={addCandidate} className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 id="add-title" className="text-lg font-semibold">
              Add a candidate
            </h2>
            <button
              type="button"
              onClick={() => popup.current?.close()}
              aria-label="Close"
              className="btn-plain px-3 py-1"
            >
              ✕
            </button>
          </div>
          <label className="block">
            Name
            <input name="name" required maxLength={100} className="field" />
          </label>
          <label className="block">
            Email
            <input name="email" type="email" required maxLength={200} className="field" />
          </label>
          <label className="block">
            Resume (PDF, up to 5 MB)
            <input name="resume" type="file" accept="application/pdf" required className="field" />
          </label>
          {jobs && jobs.length > 1 && (
            <label className="block">
              Job
              <select
                name="job"
                value={job}
                onChange={(e) => {
                  setJob(e.target.value);
                  loadTemplates(e.target.value);
                }}
                className="field"
              >
                {jobs.map((j, index) => (
                  // The first is the one that comes with the app, sent as empty.
                  <option key={j.name} value={index === 0 ? "" : j.name}>
                    {j.name}
                  </option>
                ))}
              </select>
            </label>
          )}
          {templates.length > 0 && (
            <label className="block">
              Interview template
              <select
                key={defaultTemplate}
                name="template"
                defaultValue={defaultTemplate}
                className="field"
              >
                {templates.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </select>
            </label>
          )}
          {jobsError && (
            <p role="alert" className="alert">
              {jobsError}{" "}
              <button type="button" onClick={loadJobs} className="underline">
                Try again
              </button>
            </p>
          )}
          {addError && (
            <p role="alert" className="alert">
              {addError}
            </p>
          )}
          <button disabled={busy || !jobs} className={`${button} w-full`}>
            {busy ? "Uploading…" : jobs ? "Add candidate" : "Loading jobs…"}
          </button>
        </form>
      </dialog>
      {alert}

      <input
        type="search"
        aria-label="Search candidates"
        placeholder="Search by name, email or job"
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        className="field mt-8"
      />
      <div className="mt-3 flex flex-wrap gap-2">
        {FILTERS.map(([label, test]) => (
          <button
            key={label}
            onClick={() => setFilter(label)}
            aria-pressed={filter === label}
            className={`rounded-full border px-3 py-1 text-sm ${
              filter === label ? "border-accent bg-accent text-accent-ink" : "border-line bg-card"
            }`}
          >
            {label} {found.filter(test).length}
          </button>
        ))}
      </div>
      <p className="mt-2 text-sm text-muted">
        Proceed, Hold and Reject show HR&apos;s decision, or the AI&apos;s recommendation if there is
        none yet.
      </p>

      <ul className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {shown.map((c) => (
          <li key={c.id} className="card flex flex-col items-start justify-between gap-3 p-4">
            <div className="w-full min-w-0 space-y-1 break-words">
              <Link href={`/hr/candidates/${c.id}`} className="font-medium underline">
                {c.name}
              </Link>
              <p className="text-sm">{c.role}</p>
              <p className="text-sm text-muted">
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
                <p key={reason} className="text-sm text-warn">
                  {reason}
                </p>
              ))}
              {c.decision && (
                <p className="text-sm">
                  Decision: <span className="font-medium capitalize">{c.decision}</span>
                </p>
              )}
              {c.open_flags > 0 && (
                <p className="text-sm text-danger">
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
              {c.photo_concern && <p className="text-sm text-warn">Photo check: take a look</p>}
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
            <div className="flex w-full items-center justify-between gap-3">
              <button onClick={() => copyLink(c.token)} className="btn-plain text-sm">
                {copied === c.token ? "Copied" : "Copy interview link"}
              </button>
              <button onClick={() => remove(c)} className="text-sm text-danger underline">
                Delete
              </button>
            </div>
          </li>
        ))}
      </ul>
      {candidates.length === 0 && <p className="text-muted">No candidates yet.</p>}
      {candidates.length > 0 && shown.length === 0 && (
        <p className="mt-2 text-muted">No candidates match.</p>
      )}
    </main>
  );
}
