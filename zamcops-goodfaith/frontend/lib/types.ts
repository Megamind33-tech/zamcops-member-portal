export type Category = "COMPOSER" | "AUTHOR" | "PUBLISHER";
export type Money = string;

export type Member = {
  id: number; category: Category; category_label: string; status: string; status_label: string;
  member_number: string | null; email: string; registered_on: string | null; expires_on: string | null;
  rejection_reason: string; duplicate_flag: boolean; phase: string; missing: string[];
  legal_name: string; stage_name: string; phone: string; physical_address: string; postal_address: string;
  nationality: string; biography: string; ipi_number: string; date_of_birth: string | null;
  national_id_type: string; national_id_number: string; author_category: string; contribution_notes: string;
  registration_number: string; is_legal_entity: boolean; contact_person: string; publisher_identifier: string;
};

export type Payment = {
  reference: string; purpose: string; purpose_label: string; amount: Money; currency: string; status: string;
  status_label: string; created_at: string; verified_at: string | null; failure_reason: string; has_receipt: boolean;
  catalogue: string | null;
};

export type Dashboard = {
  member: { name: string; category: Category; category_label: string; number: string | null; status: string; status_label: string; phase: string; registered_on: string | null; expires_on: string | null; days_left: number | null };
  works: { total: number; approved: number; pending: number; draft: number; rejected: number };
  outstanding_payments: { count: number; total: Money; items: Payment[] };
  activity: { at: string; kind: string; title: string; detail: string }[];
  next_actions: { code: string; label: string; missing?: string[] }[];
  catalogues: number | null;
};

export type Iswc = { state: string; state_label: string; iswc: string } | null;
export type Work = { id: number; reference: string; title: string; work_type: string; status: string; status_label: string; language: string; created_at: string; rejection_reason: string; duplicate_flag: boolean; catalogue: number | null; iswc: Iswc };
export type Contribution = { id: number; name: string; is_member: boolean; ipi: string; role: string; role_label: string };
export type Claim = { id: number; holder: string; kind: string; kind_label: string; rights_category: string; territory: string; percentage: string; verification: string; conflict: boolean; current: boolean; effective_from: string | null; effective_to: string | null; dispute_note: string };
export type Ownership = { status: "complete" | "incomplete" | "conflict" | "disputed"; issues: string[] };
export type WorkDetail = Work & { lyrics: string; existing_cwr_reference: string; editable: boolean; alt_titles: string[]; on_behalf_of: string | null; contributions: Contribution[]; claims: Claim[]; ownership: Ownership; documents: { id: number; doc_type: string; description: string }[]; recordings: { id: number; format: string; duration_seconds: number | null }[] };

export type Catalogue = { id: number; name: string; status: string; status_label: string; song_count: number; fee_total: Money; paid_total: Money; fee_outstanding: Money; calculation: string };
export type CatalogueDetail = Catalogue & { works: Work[]; status_counts: Record<string, number>; has_import_errors: boolean };
export type MemberDoc = { id: number; doc_type: string; doc_type_label: string; description: string; uploaded_at: string; review: string };
export type Tariffs = { currency: string; membership: Record<Category, { first: Money; renewal: Money } | null>; catalogue: { amount: Money; block_size: number } | null; iswc_billing_enabled: boolean };
