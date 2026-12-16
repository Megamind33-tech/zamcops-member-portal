// Ties files uploaded BEFORE uploads were linked by id to the work or album they
// belong to, so staff are taken to exactly the right file.
//
//   npm run backfill:upload-links                # dry run — reports what it would link
//   npm run backfill:upload-links -- --apply     # write the links
//
// New submissions record the link themselves (UploadFile.subjectType / subjectId /
// slot). Older ones have only a file name and a title, which is how staff screens
// have been guessing. This applies that same guess ONCE, and stores the answer.
//
// Safety:
//   * Dry run unless --apply is passed.
//   * Only touches uploads that are not linked yet, and only sets the three link
//     columns — nothing else on any row is modified or deleted.
//   * A file is linked only when the match is unambiguous: exactly one stored file
//     of that type for that member carries the name. Two candidates → reported and
//     skipped, never guessed.
//   * Idempotent: linked files are excluded next time.

import { readFileSync, existsSync } from "node:fs";

function loadDotEnv(path = ".env") {
  if (!existsSync(path)) return;
  for (const line of readFileSync(path, "utf8").split("\n")) {
    const m = /^\s*([A-Z0-9_]+)\s*=\s*(.*)\s*$/.exec(line);
    if (!m) continue;
    if (process.env[m[1]]) continue;
    process.env[m[1]] = m[2].replace(/^["']|["']$/g, "");
  }
}

const json = (s, fallback) => {
  try {
    const v = JSON.parse(s || "");
    return v ?? fallback;
  } catch {
    return fallback;
  }
};

async function main() {
  loadDotEnv();
  const apply = process.argv.includes("--apply");
  console.log(`\n\x1b[1mLink uploads to their submissions\x1b[0m\n\x1b[2m${apply ? "APPLY — links will be written" : "DRY RUN — nothing will be changed"}\x1b[0m\n`);
  if (!process.env.DATABASE_URL) {
    console.error("DATABASE_URL is not set.");
    process.exit(1);
  }
  const { PrismaClient } = await import("@prisma/client");
  const prisma = new PrismaClient();
  try {
    // Candidate files: stored (bytes or url) and not yet linked. `data` is not selected.
    const all = await prisma.uploadFile.findMany({
      where: { subjectId: "", OR: [{ NOT: { url: "" } }, { NOT: { data: "" } }] },
      select: { id: true, ownerId: true, fileName: true, fileType: true, linkedTo: true },
    });
    const taken = new Set();
    const plan = [];
    let ambiguous = 0;
    let unmatched = 0;

    const find = (ownerId, fileType, fileName, linkedTo) => {
      const pool = all.filter((u) => u.ownerId === ownerId && u.fileType === fileType && !taken.has(u.id));
      const name = (fileName || "").trim();
      let hits = name ? pool.filter((u) => u.fileName === name) : [];
      if (hits.length === 0 && linkedTo) hits = pool.filter((u) => (u.linkedTo || "").trim() === linkedTo.trim());
      if (hits.length === 1) return hits[0];
      if (hits.length > 1) ambiguous++;
      else unmatched++;
      return undefined;
    };
    const link = (u, subjectType, subjectId, slot) => {
      if (!u) return;
      taken.add(u.id);
      plan.push({ id: u.id, subjectType, subjectId, slot, label: `${subjectType}:${subjectId.slice(-5)} ${slot} ← ${u.fileName}` });
    };

    const works = await prisma.workDeclaration.findMany({
      select: { id: true, ownerId: true, title: true, audioFile: true, studioReceipt: true, lyricsFile: true, ownershipSplits: true },
    });
    for (const w of works) {
      if (w.audioFile) link(find(w.ownerId, "Audio", w.audioFile, w.title), "work", w.id, "audio");
      if (w.studioReceipt) link(find(w.ownerId, "Document", w.studioReceipt, `${w.title} — studio receipt`), "work", w.id, "studioReceipt");
      if (w.lyricsFile) link(find(w.ownerId, "Lyrics", w.lyricsFile, `${w.title} — lyrics`), "work", w.id, "lyrics");
      for (const s of json(w.ownershipSplits, [])) {
        if (s?.affirmationLetter && s?.id) link(find(w.ownerId, "Document", s.affirmationLetter), "work", w.id, `affirmation:${s.id}`);
      }
    }

    const albums = await prisma.albumSubmission.findMany({ select: { id: true, ownerId: true, title: true, studioReceipt: true } });
    for (const a of albums) {
      if (a.studioReceipt) link(find(a.ownerId, "Document", a.studioReceipt, `${a.title} — studio receipt`), "album", a.id, "studioReceipt");
    }

    const singles = await prisma.songSubmission.findMany({ select: { id: true, ownerId: true, title: true, audioFile: true, lyricsFile: true } });
    for (const s of singles) {
      if (s.audioFile) link(find(s.ownerId, "Audio", s.audioFile, s.title), "single", s.id, "audio");
      if (s.lyricsFile) link(find(s.ownerId, "Lyrics", s.lyricsFile, `${s.title} — lyrics`), "single", s.id, "lyrics");
    }

    console.log(`  ${plan.length} file(s) can be linked`);
    console.log(`  ${ambiguous} skipped — more than one file matches (left for the name/title fallback)`);
    console.log(`  ${unmatched} named on a submission but no stored file found (never arrived)\n`);
    for (const p of plan.slice(0, 40)) console.log(`   ${p.label}`);
    if (plan.length > 40) console.log(`   … and ${plan.length - 40} more`);

    if (apply) {
      for (const p of plan) {
        await prisma.uploadFile.update({ where: { id: p.id }, data: { subjectType: p.subjectType, subjectId: p.subjectId, slot: p.slot } });
      }
      console.log(`\n\x1b[32mLinked ${plan.length} file(s).\x1b[0m`);
    } else if (plan.length) {
      console.log("\nRe-run with --apply to write these links.");
    }
  } finally {
    await prisma.$disconnect();
  }
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
