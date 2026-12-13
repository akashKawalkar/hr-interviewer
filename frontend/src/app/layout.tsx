import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "HR Interviewer Agent",
  description: "Runs the HR round for freshers and candidates with 0-6 years of experience.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
