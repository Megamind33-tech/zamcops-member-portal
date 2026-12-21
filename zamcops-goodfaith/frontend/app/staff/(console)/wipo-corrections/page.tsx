"use client";
import { CorrectionsDesk } from "@/components/WipoMembers";
import { useStaff } from "@/lib/staff";

export default function WipoCorrections() {
  const { me } = useStaff();
  return <CorrectionsDesk canAct={!!me?.areas.wipo_names} />;
}
