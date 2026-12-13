"use client";

import { use, useEffect, useState } from "react";

import { api, errorText } from "@/lib/api";

import { CandidateForm } from "./candidate-form";

export type State = {
  step: "consent" | "form" | "ready" | "closed";
  name: string;
  company: string;
  role: string;
  consent: { version: string; points: string[] };
};

export default function InterviewPage({ params }: PageProps<"/interview/[token]">) {
  const { token } = use(params);
  const url = `/api/interview/${encodeURIComponent(token)}`;
  const [state, setState] = useState<State | null>(null);
  const [agreed, setAgreed] = useState(false);
  const [declined, setDeclined] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api<State>(url)
      .then(setState)
      .catch((e) => setError(errorText(e)));
  }, [url]);

  async function giveConsent() {
    setError("");
    try {
      setState(
        await api<State>(`${url}/consent`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ version: state?.consent.version }),
        }),
      );
    } catch (e) {
      setError(errorText(e));
    }
  }

  const alert = error && (
    <p role="alert" className="mt-4 rounded border border-red-300 bg-red-50 p-3">
      {error}
    </p>
  );

  if (!state) {
    return (
      <main className="mx-auto w-full max-w-xl px-6 py-16">
        {alert || <p className="text-zinc-500">Loading…</p>}
      </main>
    );
  }

  return (
    <main className="mx-auto w-full max-w-xl px-6 py-12">
      <p className="text-sm text-zinc-500">
        {state.company} · {state.role}
      </p>
      <h1 className="mt-1 text-2xl font-semibold">Hello, {state.name}</h1>

      {state.step === "consent" && !declined && (
        <section className="mt-6">
          <h2 className="font-semibold">Before you start</h2>
          <ul className="mt-3 list-disc space-y-2 pl-5">
            {state.consent.points.map((point) => (
              <li key={point}>{point}</li>
            ))}
          </ul>
          <label className="mt-6 flex gap-2">
            <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
            I have read this and I agree.
          </label>
          <div className="mt-4 flex items-center gap-4">
            <button
              onClick={giveConsent}
              disabled={!agreed}
              className="rounded bg-zinc-900 px-4 py-2 text-white disabled:opacity-50"
            >
              Continue
            </button>
            <button onClick={() => setDeclined(true)} className="underline">
              I do not agree
            </button>
          </div>
        </section>
      )}

      {state.step === "consent" && declined && (
        <p className="mt-6">
          No problem. Nothing more has been recorded, and you can close this tab. If you change your
          mind, open the link again.
        </p>
      )}

      {state.step === "form" && <CandidateForm url={`${url}/form`} onDone={setState} />}

      {state.step === "ready" && (
        <p className="mt-6">
          Thank you, your details are saved. The interview chat is not available yet.
        </p>
      )}

      {state.step === "closed" && <p className="mt-6">This interview has ended.</p>}
      {alert}
    </main>
  );
}
