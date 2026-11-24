// Bearer tokens. Each token maps to an owner and a role ("user" or "admin").
//
// The tokens file is JSON:
//     {"tokens": {"<token>": {"owner": "alice", "role": "user"}},
//      "webhooks": {"alice": "https://example.com/hooks/tally"}}

import { readFileSync } from "node:fs";

import { ApiError, forbidden } from "./errors.ts";

export type Principal = { owner: string; role: string };

export const isAdmin = (p: Principal) => p.role === "admin";

export class Directory {
  tokens: Map<string, Principal>;
  webhooks: Record<string, string>;

  constructor(tokens: Map<string, Principal>, webhooks: Record<string, string>) {
    this.tokens = tokens;
    this.webhooks = webhooks;
  }

  static fromFile(path: string): Directory {
    const data = JSON.parse(readFileSync(path, "utf8"));
    const tokens = new Map<string, Principal>();
    for (const [t, v] of Object.entries<any>(data.tokens ?? {})) tokens.set(t, { owner: v.owner, role: v.role ?? "user" });
    return new Directory(tokens, { ...(data.webhooks ?? {}) });
  }

  authenticate(header: string | undefined): Principal {
    if (!header || !header.startsWith("Bearer ")) throw new ApiError(401, "unauthorized", "missing bearer token");
    const principal = this.tokens.get(header.slice("Bearer ".length).trim());
    if (!principal) throw new ApiError(401, "unauthorized", "unknown token");
    return principal;
  }
}

/** Admins can act on any account. Everyone else only on their own. */
export function requireOwner(principal: Principal, account: { owner: string }): void {
  if (isAdmin(principal)) return;
  if (account.owner !== principal.owner) throw forbidden();
}
