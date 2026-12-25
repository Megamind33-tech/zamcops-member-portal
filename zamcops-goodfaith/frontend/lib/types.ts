export type Category = "COMPOSER" | "AUTHOR" | "PUBLISHER";
export type Money = string;

export type Member = {
  has_photo: boolean; has_signature: boolean; two_factor: boolean;
  legacy_import: boolean; full_member_on?: string | null; existing_member?: boolean; fee_paid_at?: string | null; confirmed_at?: string | null; registration_deadline?: string | null;
  id: number; category: Category; category_label: string; status: string; status_label: string;
  member_number: string | null; email: string; registered_on: string | null; joined_on?: string | null; expires_on: string | null;
  rejection_reason: string; duplicate_flag: boolean; phase: string; missing: string[]; still_needed?: string[]; can_fill?: string[];
  legal_name: string; stage_name: string; phone: string; physical_address: string; postal_address: string;
  nationality: string; biography: string; ipi_number: string; ipi_issued_at?: string | null; date_of_birth: string | null;
  national_id_type: string; national_id_number: string; author_category: string; contribution_notes: string;
  registration_number: string; is_legal_entity: boolean; contact_person: string; publisher_identifier: string;
};

export type Payment = {
  reference: string; purpose: string; purpose_label: string; about: string; amount: Money; years: number; currency: string; status: string;
  status_label: string; created_at: string; verified_at: string | null; failure_reason: string; has_receipt: boolean; waiting: boolean;
};

export type Dashboard = {
  member: { name: string; category: Category; category_label: string; number: string | null; status: string; status_label: string; phase: string; registered_on: string | null; expires_on: string | null; days_left: number | null; closes_on: string | null; full_member_on?: string | null; fee_paid?: boolean; is_member?: boolean; fee_due?: string | null; registration_deadline?: string | null };
  works: { total: number; approved: number; pending: number; draft: number; rejected: number };
  outstanding_payments: { count: number; total: Money; items: Payment[] };
  activity: { at: string; kind: string; title: string; detail: string }[];
  next_actions: { code: string; label: string; missing?: string[] }[];
  catalogues: number | null; credit_requests: number; id_on_file: boolean;
};

export type Iswc = { state: string; state_label: string; iswc: string } | null;
export type Work = { id: number; reference: string; title: string; work_type: string; status: string; status_label: string; language: string; created_at: string; rejection_reason: string; duplicate_flag: boolean; catalogue: number | null; has_artwork: boolean; has_artwork_back: boolean; album: { id: number; title: string; submitted: boolean } | null; iswc: Iswc };
export type Invite = { message: string; whatsapp: string; register_url: string };
export type Contribution = { id: number; party_id: number; name: string; is_member: boolean; on_register: boolean; ipi: string; role: string; role_label: string; confirmation: "PENDING" | "CONFIRMED" | "DISPUTED"; confirmation_label: string; dispute_note: string; share: string; invite: Invite | null };
export type MemberHit = { party_id: number; register_id?: number; name: string; stage_name: string; category: Category; category_label: string; member_number: string | null };
export type CreditRequest = { id: number; work_id: number; title: string; reference: string; has_artwork: boolean; listed_by: string; role: string; role_label: string; share: string; confirmation: string; confirmation_label: string; needs_match: boolean; listed_as: string; dispute_note: string; work_status: string; until: string | null };
export type PerformerNotice = { id: number; title: string; reference: string; listed_by: string; until: string };
export type Claim = { id: number; holder: string; kind: string; kind_label: string; rights_category: string; territory: string; percentage: string; verification: string; conflict: boolean; current: boolean; effective_from: string | null; effective_to: string | null; dispute_note: string };
export type Ownership = { status: "complete" | "incomplete" | "conflict" | "disputed"; issues: string[] };
export type WorkDetail = Work & { me_party_id: number; studio_receipt: boolean; needs_cover: boolean; advice?: Invite | null; lyrics: string; existing_cwr_reference: string; youtube_url: string; editable: boolean; fee: Money; alt_titles: string[]; on_behalf_of: string | null; contributions: Contribution[]; claims: Claim[]; ownership: Ownership; album_letter: boolean; documents: { id: number; doc_type: string; description: string }[]; recordings: { id: number; format: string; duration_seconds: number | null }[];
  isrc_recordings: IsrcRecording[]; disputes: { id: number; reference: string; status: string; status_label: string; deadline: string; outcome: string }[] };
export type IsrcRecording = { id: number; isrc: string; isrc_display: string; title: string; performer: string; release_year: number | null; label: string; duration_seconds: number | null };

export type Catalogue = { id: number; name: string; status: string; status_label: string; song_count: number; fee_total: Money; paid_total: Money; fee_outstanding: Money; calculation: string };
export type CatalogueDetail = Catalogue & { works: Work[]; status_counts: Record<string, number>; has_import_errors: boolean };
export type MemberDoc = { id: number; doc_type: string; doc_type_label: string; description: string; uploaded_at: string; review: string };
export type Tariffs = { currency: string; membership: Record<Category, { first: Money; renewal: Money; max_years: number } | null>; catalogue: { amount: Money; block_size: number } | null; iswc_billing_enabled: boolean };

export type Album = { id: number; reference: string; title: string; artist: string; status: string; status_label: string; submitted: boolean; has_artwork: boolean; track_count: number; max_tracks: number; editable: boolean; missing: string[]; can_submit: boolean; fee: Money; songs_missing: number; audio_wanted: boolean; letter: boolean; profile: boolean };
export type ReleaseWriter = { party_id: number; name: string; role: string; share: string; is_member: boolean; on_register: boolean; me: boolean };
export type AlbumDetail = Album & { release_url: string; audio_url: string; songs_listed: number | null; songs_counted: number | null; block_price: Money; full_fee: Money; to_tell: (Invite & { name: string })[];
  help: { beat: string | null; beat_by: string | null; borrowed: string | null; nobody_left: boolean | null; performers: { key: string; name: string; songs: { id: number; title: string }[]; answer: "" | "WROTE" | "PERFORMED" }[] };
  me: { party_id: number; name: string; publisher: boolean };
  tracks: (Work & { writers: ReleaseWriter[]; has_audio: boolean })[] };

export type Artist = {
  id: number; party_id: number; name: string; stage_name: string; display_name: string; is_member: boolean; member_number: string | null;
  email: string; phone: string; notes: string; added: string; works: number; approved: number; pending: number; draft: number;
};
export type ArtistDetail = Artist & { recent_works: Work[] };
export type Payout = {
  id: number; amount: Money; status: string; status_label: string; method: string; method_label: string; account_name: string; account_hint: string;
  bank_name: string; requested_at: string; processed_at: string | null; reference: string; reject_reason: string;
};
export type Royalties = {
  currency: string; earned: Money; collected: Money; requested: Money; available: Money;
  this_quarter: { label: string; amount: Money }; quarters: { label: string; amount: Money }[];
  entries: { id: number; period: string; amount: Money; description: string; posted_at: string }[];
  payouts: Payout[]; can_request: boolean; cannot_request_reason: string | null;
  defaults: { method: string; account_name: string; account_number: string; bank_name: string } | null;
};


export type DisputeEntry = { id: number; kind: "STATEMENT" | "EVIDENCE" | "NOTE"; kind_label: string; text: string; author: string; at: string; file: string | null; file_name: string | null; proof: string; proof_label: string; link: string };
export type Dispute = {
  id: number; reference: string; work: { id: number; reference: string; title: string }; status: string; status_label: string; reason: string; deadline: string; overdue: boolean;
  days_left: number; outcome: string; outcome_label: string; decision: string; decided_at: string | null; created_at: string; raised_by_staff: boolean;
  mine: boolean; ground: string; ground_label: string; evidence: number;
};
export type DisputeDetail = Dispute & {
  can_decide?: boolean; can_open_work?: boolean;
  entries: DisputeEntry[]; contribution: { name: string; role: string } | null;
  claims: { id: number; holder: string; holder_ipi: string; kind_label: string; percentage: string; rights_category: string; verification: string; current: boolean }[];
};
export type Transfer = {
  id: number; reference: string; status: string; status_label: string; effective_date: string; note: string; from: { name: string; number: string | null }; to: { name: string; number: string | null };
  works: { id: number; reference: string; title: string }[]; decision_note: string; created_at: string; decided_at: string | null; claims_moved: number; direction?: "in" | "out";
  agreement?: string; open_disputes?: number;
};
