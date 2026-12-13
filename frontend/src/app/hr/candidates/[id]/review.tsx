"use client";

import { FormEvent, useState } from "react";

import { api, errorText } from "@/lib/api";
import { hrHeaders } from "@/lib/hr";

const field = "mt-1 w-full rounded border border-zinc-300 px-3 py-2";
const button = "rounded border border-zinc-900 px-3 py-1.5 capitalize disabled:opacity-40";

type Choice = { value: string; label: string; disabled?: boolean };

/**
 * Asks who is deciding and why, then posts that with the chosen button's value
 * under `name`.
 */
export function ReviewForm({
  url,
  name,
  choices,
  onSaved,
}: {
  url: string;
  name: "status" | "decision";
  choices: Choice[];
  onSaved: () => Promise<unknown>;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const chosen = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement;
    const data = new FormData(form);
    setError("");
    setBusy(true);
    try {
      await api(url, {
        method: "POST",
        headers: { ...hrHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({
          [name]: chosen.value,
          by: data.get("by"),
          note: data.get("note"),
        }),
      });
      form.reset();
      await onSaved();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save} className="mt-3 space-y-3">
      <label className="block">
        Your name
        <input name="by" required maxLength={100} className={field} />
      </label>
      <label className="block">
        Reason
        <textarea name="note" required maxLength={1000} rows={2} className={field} />
      </label>
      <div className="flex flex-wrap gap-3">
        {choices.map((c) => (
          <button key={c.value} value={c.value} disabled={busy || c.disabled} className={button}>
            {c.label}
          </button>
        ))}
      </div>
      {error && (
        <p role="alert" className="rounded border border-red-300 bg-red-50 p-3">
          {error}
        </p>
      )}
    </form>
  );
}
