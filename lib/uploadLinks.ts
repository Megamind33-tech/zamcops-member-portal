import { prisma } from "@/lib/db";

// Ties uploaded files to the submission they belong to, by id.
//
// A member uploads a file BEFORE the work or album exists, so the upload can only
// be tagged afterwards: the form sends the ids its upload widgets were given and
// the submission route calls this once the record is created. Staff screens then
// find a file by (subjectId, slot) instead of guessing from a file name or from
// the title the member had typed — which goes wrong the moment either changes.
//
// Ownership is enforced here: an id that does not belong to the member is ignored,
// so one member cannot claim — or expose to staff under their own work — another's file.

export type UploadSubject = "work" | "album" | "single" | "renewal";

export interface UploadLink {
  id: unknown; // as sent by the browser: anything, so it is validated
  slot: string;
}

/** Returns the ids that were linked (so callers can skip creating placeholder rows). */
export async function linkUploads(
  ownerId: string,
  subjectType: UploadSubject,
  subjectId: string,
  links: UploadLink[],
): Promise<Set<string>> {
  const linked = new Set<string>();
  for (const { id, slot } of links) {
    if (typeof id !== "string" || !id.trim() || id.length > 64) continue;
    try {
      const r = await prisma.uploadFile.updateMany({
        where: { id, ownerId },
        data: { subjectType, subjectId, slot },
      });
      if (r.count > 0) linked.add(id);
    } catch (err) {
      // Never fail a submission because a file could not be tagged; staff fall
      // back to matching by name and title.
      console.error("[uploads] could not link upload", id, err);
    }
  }
  return linked;
}
