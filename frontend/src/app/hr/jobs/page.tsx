"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";

import { api, errorText } from "@/lib/api";
import { hrHeaders, rupees } from "@/lib/hr";

type Band = { min_ctc: number; max_ctc: number };
type Job = { name: string; about: string; builtin: boolean; bands: Record<string, Band> };
type Data = { levels: string[]; jobs: Job[] };

const url = "/api/hr/jobs";
const LAKH = 100_000;
const LEVELS: Record<string, string> = {
  fresher: "Fresher",
  "0-2": "0 to 2 years",
  "2-4": "2 to 4 years",
  "4-6": "4 to 6 years",
};

const load = () => api<Data>(url, { headers: hrHeaders() });

export default function JobsPage() {
  const [data, setData] = useState<Data | null>(null);
  const [editing, setEditing] = useState<Job | null>(null); // null: adding a new one
  const [round, setRound] = useState(0); // a new number empties the form
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState("");

  useEffect(() => {
    Promise.resolve()
      .then(load)
      .then(setData)
      .catch((e) => setError(errorText(e)));
  }, []);

  function edit(job: Job | null) {
    setEditing(job);
    setRound((n) => n + 1);
    setError("");
    setSaved("");
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!data) return;
    const form = new FormData(event.currentTarget);
    const pay = (field: string) => Math.round(Number(form.get(field)) * LAKH);
    const job = {
      name: editing?.name ?? String(form.get("name")).trim(),
      about: editing?.builtin ? editing.about : String(form.get("about")),
      bands: Object.fromEntries(
        data.levels.map((level) => [
          level,
          { min_ctc: pay(`min ${level}`), max_ctc: pay(`max ${level}`) },
        ]),
      ),
    };
    setError("");
    setSaved("");
    setBusy(true);
    try {
      await api(url, {
        method: editing ? "PUT" : "POST",
        headers: { ...hrHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify(job),
      });
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
      return;
    }
    edit(null); // saved: the form is emptied, whatever happens to the list
    try {
      setData(await load());
      setSaved(`Saved ${job.name}.`);
    } catch (e) {
      setSaved(`Saved ${job.name}, but the list did not refresh. ${errorText(e)}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto w-full max-w-3xl px-6 py-12">
      <Link href="/hr" className="underline">
        ← All candidates
      </Link>
      <h1 className="mt-4 text-2xl font-semibold">Jobs</h1>
      <p className="mt-1 text-muted">The roles you interview for, each with its own salary bands.</p>
      {!data && !error && <p className="mt-6 text-muted">Loading…</p>}

      {data && (
        <ul className="card mt-6 divide-y divide-line p-4">
          {data.jobs.map((job) => (
            <li key={job.name} className="flex items-start gap-3 py-3">
              <div className="mr-auto">
                <p className="font-medium">{job.name}</p>
                <p className="text-sm text-muted">
                  {data.levels
                    .filter((level) => job.bands[level])
                    .map(
                      (level) =>
                        `${LEVELS[level]}: ${rupees(job.bands[level].min_ctc)} to ${rupees(job.bands[level].max_ctc)}`,
                    )
                    .join(" · ")}
                </p>
              </div>
              <button onClick={() => edit(job)} className="text-sm underline">
                Edit
              </button>
            </li>
          ))}
        </ul>
      )}

      {data && (
        <form key={round} onSubmit={save} className="card mt-6 space-y-4 p-4">
          <h2 className="font-semibold">{editing ? `Edit ${editing.name}` : "Add a job"}</h2>
          {!editing && (
            <label className="block">
              Job title
              <input
                name="name"
                required
                minLength={2}
                maxLength={60}
                placeholder="Full Stack Engineer"
                className="field"
              />
            </label>
          )}
          {editing?.builtin ? (
            <p className="note">
              This job comes with the app. Only its salary bands can be changed here.
            </p>
          ) : (
            <label className="block">
              What the job involves, one sentence to a line
              <textarea
                name="about"
                rows={4}
                maxLength={1000}
                defaultValue={editing?.about}
                placeholder="You would build and run web applications with React and Node."
                className="field"
              />
              <span className="text-sm text-muted">
                The interviewer reads these out word for word if a candidate asks about the job.
              </span>
            </label>
          )}
          <fieldset className="space-y-2">
            <legend>Salary band, in lakhs of rupees a year</legend>
            {data.levels.map((level) => (
              <div key={level} className="flex items-center gap-3">
                <span className="w-28 shrink-0 text-sm">{LEVELS[level]}</span>
                {(["min", "max"] as const).map((end) => {
                  const figure = editing?.bands[level]?.[`${end}_ctc`];
                  return (
                    <input
                      key={end}
                      name={`${end} ${level}`}
                      type="number"
                      min={0.1}
                      max={1000}
                      step="any"
                      required
                      aria-label={`${LEVELS[level]}, ${end === "min" ? "lowest" : "highest"}`}
                      placeholder={end === "min" ? "Lowest" : "Highest"}
                      defaultValue={figure ? figure / LAKH : ""}
                      className="field"
                    />
                  );
                })}
              </div>
            ))}
          </fieldset>
          {error && (
            <p role="alert" className="alert">
              {error}
            </p>
          )}
          <div className="flex items-center gap-3">
            <button disabled={busy} className="btn">
              {busy ? "Saving…" : editing ? "Save changes" : "Add job"}
            </button>
            {editing && (
              <button type="button" onClick={() => edit(null)} className="btn-plain">
                Cancel
              </button>
            )}
            <span role="status">{saved}</span>
          </div>
        </form>
      )}
      {!data && error && (
        <p role="alert" className="mt-4 alert">
          {error}
        </p>
      )}
    </main>
  );
}
