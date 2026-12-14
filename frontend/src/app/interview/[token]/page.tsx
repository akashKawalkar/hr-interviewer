"use client";

import { use, useEffect, useState } from "react";

import { api, errorText } from "@/lib/api";

import { CandidateForm } from "./candidate-form";
import { Chat } from "./chat";
import { MicCheck } from "./mic-check";
import { PhotoCheck } from "./photo-check";

export type State = {
  step: "consent" | "form" | "ready" | "interview" | "elsewhere" | "closed";
  name: string;
  company: string;
  role: string;
  consent: { version: string; points: string[] };
  messages: { sender: "agent" | "candidate"; content: string; client_msg_id: string | null }[];
  input: "text" | "salary" | null;
  think_seconds: number;
  allow_typing: boolean;
  closing: boolean;
  no_rush: boolean;
  photo_required: boolean;
  photo_taken: boolean;
};

export default function InterviewPage({ params }: PageProps<"/interview/[token]">) {
  const { token } = use(params);
  const url = `/api/interview/${encodeURIComponent(token)}`;
  const [state, setState] = useState<State | null>(null);
  const [agreed, setAgreed] = useState(false);
  const [declined, setDeclined] = useState(false);
  const [error, setError] = useState("");
  const [sessionKey, setSessionKey] = useState("");
  const [resumed, setResumed] = useState(false);
  const [starting, setStarting] = useState(false);
  const [micWorks, setMicWorks] = useState(false);
  // Kept only in this tab: a refresh finds it again, a closed tab loses it.
  const storageKey = `interviewSession:${token}`;

  useEffect(() => {
    const saved = sessionStorage.getItem(storageKey) ?? "";
    api<State>(url, { headers: { "X-Session-Key": saved } })
      .then((loaded) => {
        setSessionKey(saved);
        setResumed(loaded.step === "interview");
        setState(loaded);
      })
      .catch((e) => setError(errorText(e)));
  }, [url, storageKey]);

  async function start() {
    setError("");
    setStarting(true);
    const key = sessionKey || crypto.randomUUID();
    sessionStorage.setItem(storageKey, key);
    setSessionKey(key);
    try {
      setState(
        await api<State>(`${url}/start`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ session_key: key }),
        }),
      );
    } catch (e) {
      setError(errorText(e));
    } finally {
      setStarting(false);
    }
  }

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

  const needsPhoto = !!state?.photo_required && !state.photo_taken;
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
        <section className="mt-6">
          <p>
            Thank you, your details are saved. The interview takes about 20 minutes, in one go.
            The interviewer speaks and you answer aloud, so find a quiet place.
          </p>
          <p className="mt-3">
            Keep this tab open until the end. Refreshing is fine, but if you close the tab you cannot
            continue.
          </p>
          <MicCheck onResult={setMicWorks} />
          {state.photo_required && (
            <PhotoCheck
              url={url}
              taken={state.photo_taken}
              onTaken={() => setState((now) => now && { ...now, photo_taken: true })}
            />
          )}
          <button
            onClick={start}
            disabled={starting || !micWorks || needsPhoto}
            className="mt-4 rounded bg-zinc-900 px-4 py-2 text-white disabled:opacity-50"
          >
            {starting ? "Starting…" : "Start the interview"}
          </button>
          {!micWorks && state.allow_typing && (
            <button
              onClick={start}
              disabled={starting || needsPhoto}
              className="ml-4 text-sm underline disabled:opacity-50"
            >
              My microphone does not work: start and type
            </button>
          )}
        </section>
      )}

      {(state.step === "interview" || state.messages.length > 0) && (
        <Chat
          url={url}
          sessionKey={sessionKey}
          state={state}
          onState={setState}
          resumed={resumed}
        />
      )}

      {state.step === "elsewhere" && (
        <p className="mt-6">
          This interview was started in another tab and cannot be continued here. If you closed that
          tab, please contact HR.
        </p>
      )}

      {state.step === "closed" && state.messages.length === 0 && (
        <p className="mt-6">This interview has ended.</p>
      )}
      {alert}
    </main>
  );
}
