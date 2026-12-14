"use client";

import { use, useEffect, useState } from "react";

import { api, errorText } from "@/lib/api";

import { CandidateForm } from "./candidate-form";
import { Chat } from "./chat";
import { MicCheck } from "./mic-check";
import { PhotoCheck } from "./photo-check";
import { Review } from "./review";

export type State = {
  step: "consent" | "form" | "ready" | "interview" | "elsewhere" | "closed";
  name: string;
  company: string;
  role: string;
  consent: { version: string; points: string[] };
  messages: { sender: "agent" | "candidate"; content: string; client_msg_id: string | null }[];
  input: "text" | "salary" | null;
  think_seconds: number;
  answer_time: string;
  allow_typing: boolean;
  closing: boolean;
  no_rush: boolean;
  photo_required: boolean;
  photo_taken: boolean;
  review: boolean; // misheard words can still be corrected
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
  const [over, setOver] = useState(false); // ended, and the goodbye has been heard
  // Kept only in this tab: a refresh finds it again, a closed tab loses it.
  const storageKey = `interviewSession:${token}`;

  useEffect(() => {
    const saved = sessionStorage.getItem(storageKey) ?? "";
    api<State>(url, { headers: { "X-Session-Key": saved } })
      .then((loaded) => {
        setSessionKey(saved);
        setResumed(loaded.step === "interview");
        setOver(loaded.step === "closed");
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
    <p role="alert" className="alert mt-4">
      {error}
    </p>
  );

  if (!state) {
    return (
      <main className="mx-auto w-full max-w-xl px-6 py-16">
        {alert || <p className="text-muted">Loading…</p>}
      </main>
    );
  }

  if (state.step === "closed" && over && state.review) {
    return (
      <Review
        url={url}
        sessionKey={sessionKey}
        onDone={() => setState((now) => now && { ...now, review: false })}
      />
    );
  }

  if (state.step === "closed" && over) {
    return (
      <main className="flex min-h-dvh items-center justify-center p-6">
        <div className="card w-full max-w-md p-8 text-center">
          <h1 className="text-2xl font-semibold">The interview is over</h1>
          <p className="mt-3 text-muted">
            You can close this tab. If you had any problem, please contact HR.
          </p>
        </div>
      </main>
    );
  }

  // Once there is a conversation, the screen is the call: stage on the left, chat on the right.
  if (state.step === "interview" || state.messages.length > 0) {
    return (
      <main className="flex min-h-dvh flex-col gap-3 px-4 pt-3 pb-4 md:h-dvh">
        <header className="flex items-center gap-3 pr-28">
          <span className="rounded-full border border-line bg-card px-3 py-1 text-sm font-semibold">
            {state.company} · {state.role}
          </span>
          <h1 className="rounded-full bg-chip px-3 py-1 text-sm font-medium text-chip-ink">
            Hello, {state.name}
          </h1>
        </header>
        <Chat
          url={url}
          sessionKey={sessionKey}
          state={state}
          onState={setState}
          resumed={resumed}
          onEnded={() => setOver(true)}
        />
        {alert}
      </main>
    );
  }

  return (
    <main className="card mx-auto my-12 w-full max-w-xl p-6">
      <p className="text-sm text-muted">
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
              className="btn"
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
            Thank you, your details are saved. The interview is done in one go.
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
            className="btn mt-4"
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

      {state.step === "elsewhere" && (
        <p className="mt-6">
          This interview was started in another tab and cannot be continued here. If you closed that
          tab, please contact HR.
        </p>
      )}

      {alert}
    </main>
  );
}
