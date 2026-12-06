import type { FieldValues, Path, UseFormSetError } from "react-hook-form";

import { ApiError } from "./errors";

/** Map backend field errors onto the form; returns the message to show at form level. */
export function applyApiError<T extends FieldValues>(
  error: unknown,
  setError: UseFormSetError<T>,
  fields: Path<T>[],
  aliases: Record<string, Path<T>> = {},
): string {
  if (!(error instanceof ApiError)) return "Something went wrong. Try again.";
  let mapped = false;
  for (const fe of error.fieldErrors) {
    const field = aliases[fe.field] ?? fields.find((f) => f === fe.field);
    if (field) {
      setError(field, { type: "server", message: fe.message });
      mapped = true;
    }
  }
  if (error.code === "RATE_LIMITED") return "Too many attempts. Wait a minute and try again.";
  if (error.code === "NETWORK_ERROR") return "Can't reach FitnessOS. Check your connection.";
  return mapped ? "" : error.detail;
}
