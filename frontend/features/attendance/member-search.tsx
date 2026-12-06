"use client";

import { Search } from "lucide-react";
import { useDeferredValue, useState } from "react";

import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useMembers } from "@/features/members/api";
import { cn } from "@/lib/utils";

export type PickedMember = { id: string; name: string; code: string };

/** Type-ahead member search (name, phone or code); used by check-in and enrolment. */
export function MemberSearch({ value, onChange, autoFocus }: { value: PickedMember | null; onChange: (m: PickedMember | null) => void; autoFocus?: boolean }) {
  const [search, setSearch] = useState("");
  const q = useDeferredValue(search.trim());
  const { data, isPending } = useMembers({ q: q.length >= 2 ? q : undefined, page: 1 });

  if (value) {
    return (
      <div className="flex items-center justify-between rounded-md border border-border p-2.5 text-sm">
        <span>
          <span className="font-medium">{value.name}</span> <span className="text-text-muted">{value.code}</span>
        </span>
        <button type="button" className="text-sm font-medium text-accent-text hover:underline" onClick={() => onChange(null)}>
          Change
        </button>
      </div>
    );
  }
  return (
    <div className="space-y-2">
      <div className="relative">
        <Search aria-hidden className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-text-muted" />
        <Input autoFocus={autoFocus} type="search" aria-label="Search members" placeholder="Name, phone or member code" className="pl-9" value={search} onChange={(e) => setSearch(e.target.value)} />
      </div>
      {q.length >= 2 &&
        (isPending ? (
          <Skeleton className="h-24" />
        ) : (
          <ul className="max-h-56 divide-y divide-border overflow-y-auto rounded-md border border-border">
            {data?.items.map((m) => (
              <li key={m.id}>
                <button
                  type="button"
                  className={cn("flex w-full items-center justify-between px-3 py-2 text-left text-sm hover:bg-surface-muted")}
                  onClick={() => onChange({ id: m.id, name: m.full_name, code: m.member_code })}
                >
                  <span className="font-medium">{m.full_name}</span>
                  <span className="text-xs text-text-muted">{m.member_code}</span>
                </button>
              </li>
            ))}
            {data?.items.length === 0 && <li className="px-3 py-2 text-sm text-text-muted">No members found.</li>}
          </ul>
        ))}
    </div>
  );
}
