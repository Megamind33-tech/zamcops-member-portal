export type Claim = {
  id: number; status: string; status_label: string; name: string; relationship: string; phone: string; email: string; note: string; date_of_death: string | null; share: string | null;
  decision_note: string; created_at: string; from_kyc: boolean; owner: { id: number; name: string; main_id: string } | null;
  documents: Record<string, boolean>; missing: string[];
};
export const DOCS: [string, string][] = [["death_certificate", "Death certificate"], ["relationship_proof", "Proof of relationship (marriage or birth certificate, or affidavit)"], ["letters", "Letters of administration or probate"]];
