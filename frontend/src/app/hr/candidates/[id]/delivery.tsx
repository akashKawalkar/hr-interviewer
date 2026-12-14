"use client";

import { type ReactNode, useEffect, useState } from "react";

import { api, errorText } from "@/lib/api";
import { hrHeaders } from "@/lib/hr";

type Answer = {
  message_id: number;
  question: string;
  start_ms: number | null;
  long_pauses: number;
  words_per_minute: number;
  baseline: boolean;
  changes: string[];
};

type Report = { compared: boolean; pitch_available: boolean; answers: Answer[] };

const muted = "text-sm text-muted";

function figures(a: Answer) {
  return [
    a.start_ms !== null && `started after ${Math.round(a.start_ms / 1000)} s`,
    a.long_pauses === 1 ? "1 long pause" : `${a.long_pauses} long pauses`,
    `${a.words_per_minute} words a minute`,
  ]
    .filter(Boolean)
    .join(" · ");
}

/** How the spoken answers sounded, beside the candidate's own first answers. */
export function Delivery({ url, jump }: { url: string; jump: (message: number) => ReactNode }) {
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    // Wrapped in a promise so that a missing passcode is shown like any other error.
    Promise.resolve()
      .then(() => api<Report>(`${url}/delivery`, { headers: hrHeaders() }))
      .then(setReport)
      .catch((e) => setError(errorText(e)));
  }, [url]);

  return (
    <section className="card mt-6 p-4">
      <h2 className="font-semibold">Delivery</h2>
      <p className={muted}>
        How longer spoken answers sounded, compared with this candidate&apos;s first two. Not scored,
        and not a reading of mood or confidence: play the answer and judge for yourself.
      </p>
      {error && <p className="mt-2 alert">{error}</p>}
      {!report && !error && <p className="mt-2">Measuring the recordings…</p>}
      {report && report.answers.length === 0 && <p className="mt-2">No spoken answer to measure.</p>}
      {report && report.answers.length > 0 && !report.compared && (
        <p className="mt-2">Too few longer answers to compare. The figures are shown as they are.</p>
      )}
      {report && !report.pitch_available && (
        <p className={muted}>Pitch is not measured: openSMILE is not installed.</p>
      )}
      {report?.answers.map((a) => (
        <div key={a.message_id} className="mt-3">
          <p className={muted}>{a.question}</p>
          <p>{figures(a)}</p>
          {a.changes.length > 0 ? (
            <ul className="mt-1 flex flex-wrap gap-2 text-sm">
              {a.changes.map((change) => (
                <li key={change} className="rounded-full border border-warn/40 bg-warn-soft px-3 py-1">
                  {change}
                </li>
              ))}
            </ul>
          ) : (
            report.compared && (
              <p className={muted}>{a.baseline ? "Used as the comparison." : "No clear change."}</p>
            )
          )}
          {jump(a.message_id)}
        </div>
      ))}
    </section>
  );
}
