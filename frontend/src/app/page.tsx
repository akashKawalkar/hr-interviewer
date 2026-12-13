import Link from "next/link";

import { SetupStatus } from "./setup-status";

export default function Home() {
  return (
    <main className="mx-auto w-full max-w-2xl px-6 py-16">
      <h1 className="text-3xl font-semibold">HR Interviewer Agent</h1>
      <p className="mt-2 text-zinc-600">
        Runs the HR round for freshers and candidates with 0–6 years of experience.
      </p>
      <SetupStatus />
      <Link href="/hr" className="mt-6 inline-block underline">
        HR sign in
      </Link>
    </main>
  );
}
