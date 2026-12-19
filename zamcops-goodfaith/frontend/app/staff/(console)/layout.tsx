"use client";
import { StaffShell } from "@/components/StaffShell";
import { StaffProvider } from "@/lib/staff";

export default function ConsoleLayout({ children }: { children: React.ReactNode }) {
  return <StaffProvider><StaffShell>{children}</StaffShell></StaffProvider>;
}
