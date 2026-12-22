"use client";
import { Field } from "@/components/ui";
import { kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Tariffs } from "@/lib/types";

/** Publishers may pay for several years at once. The server sets the price; this only shows it. */
export function YearsPicker({ id, renewal, value, onChange }: { id: string; renewal?: boolean; value: number; onChange: (n: number) => void }) {
  const p = useApi<Tariffs>("/tariffs/").data?.membership?.PUBLISHER;
  if (!p) return null;
  const price = (n: number) => (renewal ? 0 : Number(p.first) - Number(p.renewal)) + Number(p.renewal) * n;
  return (
    <Field label="Years to pay for" htmlFor={id}>
      <select id={id} className="input w-auto" value={value} onChange={(e) => onChange(Number(e.target.value))}>
        {Array.from({ length: p.max_years }, (_, i) => i + 1).map((n) => <option key={n} value={n}>{n} {n === 1 ? "year" : "years"}, {kwacha(price(n))}</option>)}
      </select>
    </Field>
  );
}
