/** The passcode was saved in this tab by the sign-in page. */
export function hrHeaders(): Record<string, string> {
  const passcode = sessionStorage.getItem("hrPasscode");
  if (!passcode) throw new Error("Please sign in first, on the candidates page.");
  return { "X-HR-Passcode": passcode };
}

export const rupees = (value: number | null) =>
  value === null ? "—" : `₹${value.toLocaleString("en-IN")}`;
