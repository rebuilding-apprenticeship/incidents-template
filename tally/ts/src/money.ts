// Money. Amounts are always integers in the currency's minor units.

import { badRequest } from "./errors.ts";

// ISO 4217 code -> number of minor units (decimal places).
export const CURRENCIES: Record<string, number> = { USD: 2, EUR: 2, GBP: 2, JPY: 0, KWD: 3 };

export const MAX_AMOUNT = 10 ** 12;

export function minorUnits(currency: string): number {
  if (!Object.hasOwn(CURRENCIES, currency)) {
    throw badRequest("invalid_currency", `unsupported currency '${currency}'`);
  }
  return CURRENCIES[currency];
}

/** A positive whole number of minor units, at most MAX_AMOUNT. */
export function parseAmount(value: unknown): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value)) {
    throw badRequest("invalid_amount", "amount must be a whole number of minor units");
  }
  if (value <= 0) throw badRequest("invalid_amount", "amount must be positive");
  if (value > MAX_AMOUNT) throw badRequest("invalid_amount", `amount must be at most ${MAX_AMOUNT}`);
  return value;
}

/** 1234 USD -> '12.34'; 1234 JPY -> '1234'; 1234 KWD -> '1.234'. */
export function formatAmount(amount: number, currency: string): string {
  const places = minorUnits(currency);
  const sign = amount < 0 ? "-" : "";
  const scale = 10 ** places;
  const whole = Math.floor(Math.abs(amount) / scale);
  const frac = Math.abs(amount) % scale;
  return places === 0 ? `${sign}${whole}` : `${sign}${whole}.${String(frac).padStart(places, "0")}`;
}

/**
 * Returns a list of `parts` amounts, in minor units, whose sum equals `amount`; no part
 * differs from another by more than one minor unit; negative or zero `parts` throws `RangeError`.
 *
 * Used by staged refunds, where a merchant refunds in instalments.
 */
export function splitRefund(amount: number, parts: number, currency: string): number[] {
  if (parts <= 0) throw new RangeError("parts must be positive");
  minorUnits(currency);
  const base = Math.floor(amount / parts);
  const extra = amount - base * parts;
  return [...Array(extra).fill(base + 1), ...Array(parts - extra).fill(base)];
}
