import { z } from "zod";

/** Mirrors the backend length rule for instant feedback; the server also checks common passwords. */
export const newPassword = z
  .string()
  .min(10, "Use at least 10 characters")
  .max(128, "Use at most 128 characters");

export const PASSWORD_HINT = "At least 10 characters. A short phrase is easier to remember than symbols.";
