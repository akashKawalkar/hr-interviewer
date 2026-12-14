import type { Metadata } from "next";
import "./globals.css";

import { ThemeScript, ThemeToggle } from "./theme";

export const metadata: Metadata = {
  title: "HR Interviewer Agent",
  description: "Runs the HR round for freshers and candidates with 0-6 years of experience.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    // The theme script may set data-theme before React takes over.
    <html lang="en" className="h-full antialiased" suppressHydrationWarning>
      <head>
        <ThemeScript />
      </head>
      <body className="min-h-full flex flex-col">
        <ThemeToggle />
        {children}
      </body>
    </html>
  );
}
