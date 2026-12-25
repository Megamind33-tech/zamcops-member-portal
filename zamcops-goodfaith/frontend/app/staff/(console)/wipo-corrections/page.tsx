"use client";
import { Suspense } from "react";
import { CorrectionsDesk } from "@/components/WipoMembers";
import { Loading } from "@/components/ui";
import { useStaff } from "@/lib/staff";

export default function WipoCorrections() {
  const { me } = useStaff();
  return <Suspense fallback={<Loading />}><CorrectionsDesk canAct={!!me?.areas.wipo_names} /></Suspense>;
}
