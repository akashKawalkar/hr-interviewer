"use client";

import { FormEvent, useState } from "react";

import { api, errorText } from "@/lib/api";

import type { State } from "./page";

const field = "mt-1 w-full rounded border border-zinc-300 px-3 py-2";
const rupees = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

/** Salaries are typed in lakhs and sent as rupees. */
const toRupees = (lakhs: string) => Math.round(Number(lakhs) * 100_000);

function SalaryInput({ name, label, min }: { name: string; label: string; min: number }) {
  const [lakhs, setLakhs] = useState("");
  return (
    <label className="block">
      {label} (lakhs per year)
      <input
        name={name}
        type="number"
        required
        min={min}
        max={1000}
        step="0.01"
        value={lakhs}
        onChange={(e) => setLakhs(e.target.value)}
        className={field}
      />
      <span className="text-sm text-zinc-500">
        {lakhs ? `${rupees.format(toRupees(lakhs))} per year` : "For example, 12.5"}
      </span>
    </label>
  );
}

export function CandidateForm({ url, onDone }: { url: string; onDone: (state: State) => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const text = (name: string) => String(data.get(name));
    setError("");
    setBusy(true);
    try {
      onDone(
        await api<State>(url, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            experience_years: Number(text("experience_years")),
            current_ctc: toRupees(text("current_ctc")),
            expected_ctc: toRupees(text("expected_ctc")),
            notice_period_days: Number(text("notice_period_days")),
            current_location: text("current_location"),
            open_to_relocate: text("open_to_relocate"),
          }),
        }),
      );
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="mt-6 space-y-4">
      <p>A few details first. You can submit this only once.</p>
      <label className="block">
        Years of full-time work (0 if none, up to 6)
        <input
          name="experience_years"
          type="number"
          required
          min={0}
          max={6}
          step="0.1"
          className={field}
        />
      </label>
      <SalaryInput name="current_ctc" label="Current salary, 0 if none" min={0} />
      <SalaryInput name="expected_ctc" label="Expected salary" min={0.01} />
      <label className="block">
        Notice period in days (0 if you can join now)
        <input
          name="notice_period_days"
          type="number"
          required
          min={0}
          max={365}
          className={field}
        />
      </label>
      <label className="block">
        Current location
        <input name="current_location" required maxLength={100} className={field} />
      </label>
      <label className="block">
        Are you open to relocating?
        <select name="open_to_relocate" required defaultValue="" className={field}>
          <option value="" disabled>
            Choose one
          </option>
          <option value="yes">Yes</option>
          <option value="no">No</option>
          <option value="depends">It depends</option>
        </select>
      </label>
      <button disabled={busy} className="rounded bg-zinc-900 px-4 py-2 text-white disabled:opacity-50">
        {busy ? "Saving…" : "Submit"}
      </button>
      {error && (
        <p role="alert" className="rounded border border-red-300 bg-red-50 p-3">
          {error}
        </p>
      )}
    </form>
  );
}
