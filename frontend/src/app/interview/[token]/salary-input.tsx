import { useState } from "react";

const rupees = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

/** Salaries are typed in lakhs and sent as rupees. */
export const toRupees = (lakhs: string) => Math.round(Number(lakhs) * 100_000);

export function SalaryInput({ name, label, min }: { name: string; label: string; min: number }) {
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
        className="mt-1 w-full rounded border border-zinc-300 px-3 py-2"
      />
      <span className="text-sm text-zinc-500">
        {lakhs ? `${rupees.format(toRupees(lakhs))} per year` : "For example, 12.5"}
      </span>
    </label>
  );
}
