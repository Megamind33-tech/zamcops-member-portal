"use client";

import React from "react";
import { Trash2 } from "lucide-react";
import { AdminHeader } from "@/components/admin/AdminShell";
import { Panel, Th, Td, StatusBadge, ReviewActions } from "@/components/admin/widgets";
import { useAdminData } from "@/lib/adminClient";
import { CoverArt } from "@/components/media/CoverArt";
import { Illustration } from "@/components/media/Illustration";
import { formatDate } from "@/lib/format";
import Link from "next/link";
import { FileLine, findUpload } from "@/components/admin/SubmissionFiles";

export default function AdminSongsPage() {
  const { singles, members, uploads, setReviewStatus, deleteSubmission } = useAdminData();
  const memberOf = (id: string) => members.find((m) => m.id === id);

  const del = async (id: string, title: string) => {
    if (!window.confirm(`Permanently delete the single “${title}”? This can't be undone.`)) return;
    await deleteSubmission("single", id);
  };

  return (
    <div>
      <AdminHeader title="Song registrations" subtitle={`${singles.length} songs with artwork`} />
      <Panel title="Singles">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[980px]">
            <thead className="bg-zam-canvas">
              <tr>
                <Th>Title</Th>
                <Th>Member</Th>
                <Th>Details</Th>
                <Th>Files</Th>
                <Th>Submitted</Th>
                <Th>Status</Th>
                <Th className="text-right">Actions</Th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zam-line">
              {singles.map((s) => (
                <tr key={s.id} className="hover:bg-zam-canvas">
                  <Td className="font-semibold text-zam-ink">
                    <div className="flex items-center gap-3">
                      <CoverArt
                          src={s.coverArt ? `/api/admin/media/song/${s.id}` : undefined}
                          seed={s.title}
                          size={40}
                          rounded="rounded-lg"
                        />
                      <span>{s.title}</span>
                    </div>
                  </Td>
                  <Td className="text-xs align-top">
                    {(() => {
                      const m = memberOf(s.ownerId);
                      return m ? (
                        <div>
                          <Link href={`/admin/members/${m.id}`} className="font-semibold text-zam-orange hover:underline">
                            {m.fullName}
                          </Link>
                          <div className="text-zam-muted">{m.memberNumber}</div>
                          <div className="text-zam-muted">{m.phone}</div>
                        </div>
                      ) : (
                        <span className="text-zam-muted">—</span>
                      );
                    })()}
                  </Td>
                  <Td className="text-xs text-zam-muted align-top">
                    <div>{[s.artistName, s.genre].filter(Boolean).join(" · ") || "—"}</div>
                    {s.featuredArtists ? <div>Featuring {s.featuredArtists}</div> : null}
                    {s.producer ? <div>Producer: {s.producer}</div> : null}
                    {s.isrc ? <div>ISRC {s.isrc}</div> : null}
                    {s.releaseDate ? <div>Released {formatDate(s.releaseDate)}</div> : null}
                    {s.ownershipSplits.length > 0 && (
                      <div className="mt-1">
                        {s.ownershipSplits.map((sp) => (
                          <div key={sp.id}>
                            {sp.party} ({sp.role}) — {sp.performancePct ?? sp.percentage ?? 0}% / {sp.recordingPct ?? sp.percentage ?? 0}%
                          </div>
                        ))}
                      </div>
                    )}
                    {s.status === "Rejected" && s.rejectionReason ? (
                      <div className="mt-1 text-zam-red">Rejected: {s.rejectionReason}</div>
                    ) : null}
                  </Td>
                  <Td className="align-top">
                    <div className="space-y-1.5">
                      <FileLine
                        label="Audio"
                        fileName={s.audioFile}
                        upload={findUpload(s, uploads, "Audio", s.audioFile, s.title)}
                        audio
                      />
                      <FileLine
                        label="Lyrics"
                        fileName={s.lyricsFile}
                        upload={findUpload(s, uploads, "Lyrics", s.lyricsFile, `${s.title} — lyrics`)}
                      />
                      {!s.audioFile && !s.lyricsFile && <span className="text-xs text-zam-muted">—</span>}
                    </div>
                  </Td>
                  <Td className="text-zam-muted">{formatDate(s.submittedAt)}</Td>
                  <Td>
                    <StatusBadge status={s.status} />
                  </Td>
                  <Td>
                    <div className="flex items-center justify-end gap-2">
                      <ReviewActions
                        disabled={s.status === "Approved" || s.status === "Rejected"}
                        onApprove={() => setReviewStatus("single", s.id, "Approved")}
                        onReject={(reason) => setReviewStatus("single", s.id, "Rejected", reason)}
                        onUnderReview={() => setReviewStatus("single", s.id, "Under Review")}
                      />
                      <button
                        onClick={() => del(s.id, s.title)}
                        title="Delete single"
                        className="inline-flex items-center gap-1 rounded-lg bg-zam-red/10 px-2.5 py-1.5 text-xs font-semibold text-zam-red transition hover:bg-zam-red/20"
                      >
                        <Trash2 size={14} /> Delete
                      </button>
                    </div>
                  </Td>
                </tr>
              ))}
              {singles.length === 0 && (
                <tr>
                  <Td className="py-8 text-center text-zam-muted">
                    <div className="flex flex-col items-center gap-3">
                      <Illustration name="waveform" />
                      <span>No song submissions yet.</span>
                    </div>
                  </Td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}
