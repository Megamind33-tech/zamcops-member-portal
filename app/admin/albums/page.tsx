"use client";

import React from "react";
import { Download, Trash2 } from "lucide-react";
import { AdminHeader } from "@/components/admin/AdminShell";
import { Panel, Th, Td, StatusBadge, ReviewActions } from "@/components/admin/widgets";
import { useAdminData } from "@/lib/adminClient";
import { CoverArt } from "@/components/media/CoverArt";
import { Illustration } from "@/components/media/Illustration";
import { formatDate } from "@/lib/format";
import { linkedUpload, uploadFor } from "@/lib/works";
import { FileLine, findUpload } from "@/components/admin/SubmissionFiles";

export default function AdminAlbumsPage() {
  const { albums, works, uploads, setReviewStatus, deleteSubmission } = useAdminData();

  const del = async (id: string, title: string) => {
    if (!window.confirm(`Permanently delete the album “${title}”? This can't be undone.`)) return;
    await deleteSubmission("album", id);
  };

  return (
    <div>
      <AdminHeader title="Album Submissions Review" subtitle={`${albums.length} albums`} />
      <Panel title="Albums">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[760px]">
            <thead className="bg-zam-canvas">
              <tr>
                <Th>Album</Th>
                <Th>Recording credit</Th>
                <Th>Tracks</Th>
                <Th>Studio</Th>
                <Th>Release</Th>
                <Th>Submitted</Th>
                <Th>Status</Th>
                <Th className="text-right">Actions</Th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zam-line">
              {albums.map((a) => {
                const receipt = a.studioReceipt
                  ? linkedUpload(uploads, "album", a.id, "studioReceipt") ??
                    uploadFor({ ownerId: a.ownerId, title: a.title }, uploads, "Document", a.studioReceipt)
                  : undefined;
                return (
                <tr key={a.id} className="align-top hover:bg-zam-canvas">
                  <Td className="font-semibold text-zam-ink">
                    <div className="flex items-center gap-3">
                      {a.coverArt ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img src={a.coverArt} alt={`${a.title} cover`} className="h-10 w-10 shrink-0 rounded-lg object-cover ring-1 ring-zam-line" />
                      ) : (
                        <CoverArt
                          src={a.coverArt ? `/api/admin/media/album/${a.id}` : undefined}
                          seed={a.title}
                          size={40}
                          rounded="rounded-lg"
                        />
                      )}
                      <div className="min-w-0">
                        {a.title}
                        <span className="mt-1 block text-xs font-normal text-zam-muted">
                          {a.tracks.map((t) => t.title).join(" · ")}
                        </span>
                      </div>
                    </div>
                  </Td>
                  <Td>{a.artistName}</Td>
                  <Td className="align-top">
                    <div className="text-xs font-semibold text-zam-ink">{a.tracks.length} tracks</div>
                    <div className="mt-1.5 space-y-1.5">
                      {a.tracks.map((t, i) => (
                        <FileLine
                          key={t.id}
                          label={`${i + 1}. ${t.title}`}
                          fileName={t.audioFile}
                          upload={findUpload(a, uploads, "Audio", t.audioFile, `${a.title} · ${t.title || `Track ${i + 1}`}`, {
                            type: "work",
                            // the track's own declaration, found by its place in the batch
                            id: works.find((w) => w.batchId === a.id && w.workNo === String(i + 1))?.id,
                            slot: "audio",
                          })}
                          audio
                        />
                      ))}
                    </div>
                  </Td>
                  <Td className="text-xs">
                    {!a.studioReceipt ? (
                      <span className="font-semibold text-zam-red">No studio receipt</span>
                    ) : receipt ? (
                      <span className="flex items-center gap-1.5">
                        <a
                          href={`/api/admin/files/${receipt.id}`}
                          target="_blank"
                          rel="noreferrer"
                          className="max-w-[140px] truncate font-semibold text-zam-orange hover:underline"
                        >
                          {a.studioReceipt}
                        </a>
                        <a
                          href={`/api/admin/files/${receipt.id}?download=1`}
                          title={`Download ${a.studioReceipt}`}
                          className="text-zam-muted hover:text-zam-ink"
                        >
                          <Download size={12} />
                        </a>
                      </span>
                    ) : (
                      <span className="font-semibold text-zam-red">{a.studioReceipt} — not uploaded</span>
                    )}
                  </Td>
                  <Td className="text-zam-muted">{a.releaseDate ? formatDate(a.releaseDate) : "—"}</Td>
                  <Td className="text-zam-muted">{formatDate(a.submittedAt)}</Td>
                  <Td>
                    <StatusBadge status={a.status} />
                  </Td>
                  <Td>
                    <div className="flex items-center justify-end gap-2">
                      <ReviewActions
                        disabled={a.status === "Approved" || a.status === "Rejected"}
                        onApprove={() => setReviewStatus("album", a.id, "Approved")}
                        onReject={(reason) => setReviewStatus("album", a.id, "Rejected", reason)}
                        onUnderReview={() => setReviewStatus("album", a.id, "Under Review")}
                      />
                      <button
                        onClick={() => del(a.id, a.title)}
                        title="Delete album"
                        className="inline-flex items-center gap-1 rounded-lg bg-zam-red/10 px-2.5 py-1.5 text-xs font-semibold text-zam-red transition hover:bg-zam-red/20"
                      >
                        <Trash2 size={14} /> Delete
                      </button>
                    </div>
                  </Td>
                </tr>
                );
              })}
              {albums.length === 0 && (
                <tr>
                  <Td className="py-8 text-center text-zam-muted">
                    <div className="flex flex-col items-center gap-3">
                      <Illustration name="vinyl" />
                      <span>No album submissions yet.</span>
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
