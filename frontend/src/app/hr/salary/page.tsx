"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { api, errorText } from "@/lib/api";
import { hrHeaders, rupees } from "@/lib/hr";

type Salary = {
  bands: { role: string; level: string; min_ctc: number; max_ctc: number }[];
  candidates: {
    id: string;
    name: string;
    level: string;
    min_ctc: number | null;
    max_ctc: number | null;
    form_expected: number;
    form_position: string | null;
    interview_expected: number | null;
    interview_position: string | null;
    flag_status: string | null;
  }[];
};

const cell = "border-b border-line py-2 pr-4 align-top";

function Figure({ value, position }: { value: number | null; position: string | null }) {
  return (
    <td className={cell}>
      {rupees(value)}
      {position && (
        <span className={`block text-sm ${position === "within" ? "text-ok" : "text-danger"}`}>
          {position} band
        </span>
      )}
    </td>
  );
}

export default function SalaryPage() {
  const [data, setData] = useState<Salary | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.resolve()
      .then(() => api<Salary>("/api/hr/salary", { headers: hrHeaders() }))
      .then(setData)
      .catch((e) => setError(errorText(e)));
  }, []);

  return (
    <main className="mx-auto w-full max-w-4xl px-6 py-12">
      <Link href="/hr" className="underline">
        ← All candidates
      </Link>
      <h1 className="mt-4 text-2xl font-semibold">Salary band check</h1>
      {error && (
        <p role="alert" className="mt-4 alert">
          {error}
        </p>
      )}
      {!data && !error && <p className="mt-6 text-muted">Loading…</p>}

      {data && (
        <>
          <h2 className="mt-6 font-semibold">Candidates</h2>
          <p className="text-sm text-muted">
            Annual figures. A figure outside the band needs a person to review its flag.
          </p>
          <table className="card mt-2 w-full border-separate border-spacing-0 px-4 text-left">
            <thead className="text-sm text-muted">
              <tr>
                {["Candidate", "Band", "Expected (form)", "Expected (interview)", "Flag"].map((h) => (
                  <th key={h} className={`${cell} font-normal`}>
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.candidates.map((c) => (
                <tr key={c.id}>
                  <td className={cell}>
                    <Link href={`/hr/candidates/${c.id}`} className="underline">
                      {c.name}
                    </Link>
                  </td>
                  <td className={cell}>
                    {rupees(c.min_ctc)} to {rupees(c.max_ctc)}
                    <span className="block text-sm text-muted">{c.level}</span>
                  </td>
                  <Figure value={c.form_expected} position={c.form_position} />
                  <Figure value={c.interview_expected} position={c.interview_position} />
                  <td className={cell}>
                    {c.flag_status === "open" ? (
                      <Link href={`/hr/candidates/${c.id}`} className="font-medium underline">
                        Review
                      </Link>
                    ) : (
                      (c.flag_status ?? "—")
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {data.candidates.length === 0 && <p className="mt-2 text-muted">No forms yet.</p>}

          <h2 className="mt-8 font-semibold">Approved bands</h2>
          <table className="card mt-2 border-separate border-spacing-0 px-4 text-left">
            <tbody>
              {data.bands.map((b) => (
                <tr key={`${b.role} ${b.level}`}>
                  <td className={cell}>{b.role}</td>
                  <td className={cell}>{b.level}</td>
                  <td className={cell}>
                    {rupees(b.min_ctc)} to {rupees(b.max_ctc)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </main>
  );
}
