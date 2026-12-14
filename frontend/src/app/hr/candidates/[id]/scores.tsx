"use client";

import type { ReactNode } from "react";

type Check = {
  id: string;
  label: string;
  status: "passed" | "not_found" | "not_asked" | "unverified";
  quote: string;
  message_id: number | null;
};

type Subcriterion = {
  id: string;
  name: string;
  score: number | null;
  status: string;
  checks: Check[];
};

export type Score = {
  id: string;
  name: string;
  score: number | null;
  subcriteria?: Subcriterion[]; // missing on older scorecards, which have the three below
  quote?: string;
  reason?: string;
  message_id?: number | null;
};

const WHY_NOT: Record<string, string> = {
  switched_off: "not in this template",
  not_reached: "not asked",
  no_answer: "no answer given",
  not_enough: "too little to judge: no follow-up or pushback",
  unverified: "the AI's evidence could not be verified",
  error: "the AI could not be reached; use Score again",
};

const MARKS = {
  passed: { mark: "✓", tone: "text-ok", words: "Shown" },
  not_found: { mark: "✗", tone: "text-danger", words: "Not found" },
  not_asked: { mark: "–", tone: "text-muted", words: "Not asked" },
  unverified: { mark: "?", tone: "text-muted", words: "Could not be verified" },
};

const outOfFive = (score: number) => `${score.toFixed(1)} / 5`;

export function Scores({
  scores,
  quote,
  jump,
}: {
  scores: Score[];
  quote: (text: string, message: number | null) => ReactNode;
  jump: (message: number) => ReactNode;
}) {
  return (
    <ul className="divide-y divide-line">
      {scores.map((s) => {
        const heading = (
          <span className="inline-flex w-[calc(100%-1.5rem)] justify-between gap-4 font-medium">
            {s.name}
            <span>{s.score !== null ? outOfFive(s.score) : "Not assessed"}</span>
          </span>
        );
        if (!s.subcriteria) {
          return (
            <li key={s.id} className="py-3">
              <p>{heading}</p>
              {s.quote && quote(s.quote, s.message_id ?? null)}
              <p className="text-sm text-muted">{s.reason}</p>
            </li>
          );
        }
        return (
          <li key={s.id} className="py-3">
            <details>
              <summary className="cursor-pointer">{heading}</summary>
              {s.subcriteria.map((sub) => (
                <div key={sub.id} className="mt-3 pl-4">
                  <p className="flex justify-between gap-4">
                    <span className="font-medium">{sub.name}</span>
                    <span>{sub.score !== null ? outOfFive(sub.score) : "Not assessed"}</span>
                  </p>
                  {sub.score === null && (
                    <p className="text-sm text-muted">{WHY_NOT[sub.status] ?? sub.status}</p>
                  )}
                  {["scored", "unverified"].includes(sub.status) && (
                    <ul className="mt-1 space-y-1 text-sm">
                      {sub.checks.map((check) => (
                        <li key={check.id} className="flex gap-2">
                          <span className={MARKS[check.status].tone} aria-hidden>
                            {MARKS[check.status].mark}
                          </span>
                          <span>
                            <span className="sr-only">{MARKS[check.status].words}: </span>
                            {check.label}{" "}
                            {check.status === "passed" && quote(check.quote, check.message_id)}
                            {check.status === "not_found" && (
                              <>
                                <span className="text-muted">· not found · </span>
                                {check.message_id !== null && jump(check.message_id)}
                              </>
                            )}
                            {check.status === "not_asked" && (
                              <span className="text-muted">· not asked</span>
                            )}
                            {check.status === "unverified" && (
                              <span className="text-muted">· could not be verified</span>
                            )}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              ))}
            </details>
          </li>
        );
      })}
    </ul>
  );
}
