"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { api, errorText } from "@/lib/api";
import { hrHeaders } from "@/lib/hr";

type Level = "fresher" | "experienced";
type Item = { kind: "bank" | "fixed" | "theme"; id: string; text: string; assesses: string[] };
type Template = { id: string; name: string; builtin: boolean; fresher: Item[]; experienced: Item[] };
type Question = { id: string; stage: string; text: string; assesses: string[] };
type Competency = { name: string; subcriteria: { id: string; name: string }[] };
type Data = {
  role: string;
  default: string;
  templates: Template[];
  bank: Record<Level, Question[]>;
  competencies: Competency[];
};

const url = "/api/hr/templates";
const LEVELS: [Level, string][] = [
  ["fresher", "Freshers"],
  ["experienced", "Experienced"],
];

/** The scores a list of items can give. */
function covered(items: Item[], bank: Question[]) {
  return new Set(
    items.flatMap((item) =>
      item.kind === "bank" ? (bank.find((q) => q.id === item.id)?.assesses ?? []) : item.assesses,
    ),
  );
}

function lost(items: Item[], bank: Question[], competencies: Competency[]) {
  const scored = covered(items, bank);
  return competencies.flatMap((c) => {
    const missing = c.subcriteria.filter((s) => !scored.has(s.id));
    if (missing.length === 0) return [];
    return missing.length === c.subcriteria.length
      ? [`${c.name} (all of it)`]
      : missing.map((s) => s.name);
  });
}

export default function TemplatesPage() {
  const [data, setData] = useState<Data | null>(null);
  const [open, setOpen] = useState(""); // id of the template being looked at
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [job, setJob] = useState(""); // empty: the one that comes with the app
  const [jobs, setJobs] = useState<string[]>([]);
  const jobUrl = job ? `${url}?job=${encodeURIComponent(job)}` : url;

  useEffect(() => {
    Promise.resolve()
      .then(() => api<{ jobs: { name: string }[] }>("/api/hr/jobs", { headers: hrHeaders() }))
      .then((loaded) => setJobs(loaded.jobs.map((j) => j.name)))
      .catch(() => setJobs([])); // the built-in job's templates still work
  }, []);

  useEffect(() => {
    let wanted = true; // a slow reply for another job is ignored
    Promise.resolve()
      .then(() => api<Data>(jobUrl, { headers: hrHeaders() }))
      .then((loaded) => {
        if (!wanted) return;
        setData(loaded);
        setOpen(loaded.default);
      })
      .catch((e) => wanted && setError(errorText(e)));
    return () => {
      wanted = false;
    };
  }, [jobUrl]);

  function choose(name: string) {
    setData(null);
    setError("");
    setSaved(false);
    setJob(name);
  }

  function change(next: (old: Data) => Data) {
    setSaved(false);
    setData((old) => old && next(old));
  }

  const update = (id: string, next: (t: Template) => Template) =>
    change((old) => ({ ...old, templates: old.templates.map((t) => (t.id === id ? next(t) : t)) }));

  function copy(template: Template) {
    const id = `own_${crypto.randomUUID().slice(0, 8)}`;
    const name = `Copy of ${template.name}`.slice(0, 60);
    change((old) => ({
      ...old,
      templates: [...old.templates, { ...template, id, name, builtin: false }],
    }));
    setOpen(id);
  }

  function remove(id: string) {
    change((old) => ({
      ...old,
      default: old.default === id ? "quick" : old.default,
      templates: old.templates.filter((t) => t.id !== id),
    }));
    setOpen("quick");
  }

  async function save() {
    if (!data) return;
    setError("");
    setBusy(true);
    try {
      await api(jobUrl, {
        method: "PUT",
        headers: { ...hrHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({
          default: data.default,
          custom: data.templates.filter((t) => !t.builtin),
        }),
      });
      setSaved(true);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  const current = data?.templates.find((t) => t.id === open);

  return (
    <main className="mx-auto w-full max-w-3xl px-6 py-12">
      <Link href="/hr" className="underline">
        ← All candidates
      </Link>
      <h1 className="mt-4 text-2xl font-semibold">Interview templates</h1>
      {jobs.length > 1 && (
        <label className="mt-4 block">
          Job
          <select
            value={job}
            disabled={busy}
            onChange={(e) => choose(e.target.value)}
            className="field"
          >
            {jobs.map((name, index) => (
              <option key={name} value={index === 0 ? "" : name}>
                {name}
              </option>
            ))}
          </select>
          <span className="text-sm text-muted">Save before choosing another job.</span>
        </label>
      )}
      {data && (
        <p className="mt-1 text-muted">
          {data.role}. Changes apply to interviews started after you save.
        </p>
      )}
      {!data && !error && <p className="mt-6 text-muted">Loading…</p>}

      {data && (
        <ul className="card mt-6 divide-y divide-line p-4">
          {data.templates.map((t) => (
            <li key={t.id} className="flex flex-wrap items-center gap-3 py-2">
              <button
                onClick={() => setOpen(t.id)}
                aria-pressed={open === t.id}
                className={`mr-auto text-left ${open === t.id ? "font-semibold" : "underline"}`}
              >
                {t.name}
              </button>
              <label className="flex items-center gap-2 text-sm">
                <input
                  type="radio"
                  name="default"
                  checked={data.default === t.id}
                  onChange={() => change((old) => ({ ...old, default: t.id }))}
                />
                Default
              </label>
              <button onClick={() => copy(t)} className="text-sm underline">
                Copy
              </button>
            </li>
          ))}
        </ul>
      )}

      {data && current && (
        <>
          {current.builtin ? (
            <p className="mt-6 note">
              This one comes with the app and cannot be edited. Use Copy to make your own.
            </p>
          ) : (
            <div className="mt-6 flex flex-wrap items-end gap-3">
              <label className="grow">
                Name
                <input
                  value={current.name}
                  maxLength={60}
                  onChange={(e) => update(current.id, (t) => ({ ...t, name: e.target.value }))}
                  className="field"
                />
              </label>
              <button onClick={() => remove(current.id)} className="btn-plain">
                Delete
              </button>
            </div>
          )}
          {LEVELS.map(([level, label]) => (
            <Questions
              key={`${current.id}-${level}`}
              label={label}
              items={current[level]}
              bank={data.bank[level]}
              competencies={data.competencies}
              locked={current.builtin}
              onChange={(items) => update(current.id, (t) => ({ ...t, [level]: items }))}
            />
          ))}
        </>
      )}

      {error && (
        <p role="alert" className="mt-4 alert">
          {error}
        </p>
      )}
      {data && (
        <div className="mt-6 flex items-center gap-3">
          <button onClick={save} disabled={busy} className="btn">
            {busy ? "Saving…" : "Save"}
          </button>
          <span role="status">{saved && "Saved."}</span>
        </div>
      )}
    </main>
  );
}

/** One level's questions: ticked from the bank, then HR's own questions and themes. */
function Questions({
  label,
  items,
  bank,
  competencies,
  locked,
  onChange,
}: {
  label: string;
  items: Item[];
  bank: Question[];
  competencies: Competency[];
  locked: boolean;
  onChange: (items: Item[]) => void;
}) {
  const names = new Map(
    competencies.flatMap((c) => c.subcriteria.map((s) => [s.id, s.name] as const)),
  );
  const chosen = new Set(items.filter((i) => i.kind === "bank").map((i) => i.id));
  const own = items.filter((i) => i.kind !== "bank");
  const missing = lost(items, bank, competencies);
  const scores = (ids: string[]) =>
    ids.length ? `Scores: ${ids.map((id) => names.get(id)).join(", ")}` : "Not scored";

  const add = (kind: Item["kind"]) => onChange([...items, { kind, id: "", text: "", assesses: [] }]);
  const set = (item: Item, next: Partial<Item>) =>
    onChange(items.map((i) => (i === item ? { ...i, ...next } : i)));

  return (
    <section className="card mt-6 p-4">
      <h2 className="font-semibold">
        {label}{" "}
        <span className="text-sm font-normal text-muted">{items.length} questions</span>
      </h2>
      <ul className="mt-2 divide-y divide-line">
        {bank
          .filter((q) => !locked || chosen.has(q.id))
          .map((q) => (
            <li key={q.id} className="py-2">
              <label className="flex items-start gap-3">
                <input
                  type="checkbox"
                  checked={chosen.has(q.id)}
                  disabled={locked}
                  onChange={(e) =>
                    onChange(
                      e.target.checked
                        ? [...items, { kind: "bank", id: q.id, text: "", assesses: [] }]
                        : items.filter((i) => i.id !== q.id),
                    )
                  }
                  className="mt-1 size-4"
                />
                <span>
                  {q.text}
                  <span className="block text-sm text-muted">{scores(q.assesses)}</span>
                </span>
              </label>
            </li>
          ))}
        {own.map((item, index) => (
          <li key={index} className="space-y-2 py-3">
            <label className="block">
              {item.kind === "theme"
                ? "Theme (the AI words a question for each candidate)"
                : "Your question (asked word for word)"}
              <input
                value={item.text}
                maxLength={300}
                placeholder={item.kind === "theme" ? "How they test what they build" : ""}
                onChange={(e) => set(item, { text: e.target.value })}
                className="field"
              />
            </label>
            <details>
              <summary className="cursor-pointer text-sm text-muted">
                {scores(item.assesses)}
              </summary>
              <div className="mt-2 grid gap-1 text-sm sm:grid-cols-2">
                {[...names].map(([id, name]) => (
                  <label key={id} className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={item.assesses.includes(id)}
                      onChange={(e) =>
                        set(item, {
                          assesses: e.target.checked
                            ? [...item.assesses, id]
                            : item.assesses.filter((s) => s !== id),
                        })
                      }
                    />
                    {name}
                  </label>
                ))}
              </div>
            </details>
            <button
              onClick={() => onChange(items.filter((i) => i !== item))}
              className="text-sm underline"
            >
              Remove
            </button>
          </li>
        ))}
      </ul>
      {!locked && (
        <div className="mt-3 flex gap-3">
          <button onClick={() => add("theme")} className="btn-plain text-sm">
            Add a theme
          </button>
          <button onClick={() => add("fixed")} className="btn-plain text-sm">
            Add your own question
          </button>
        </div>
      )}
      {missing.length > 0 && (
        <p className="mt-3 note">Will not be assessed: {missing.join(", ")}.</p>
      )}
      {!bank.some((q) => q.stage === "salary" && chosen.has(q.id)) && (
        <p className="mt-3 note">
          Without the salary question, an expected salary outside the band raises no flag.
        </p>
      )}
    </section>
  );
}
