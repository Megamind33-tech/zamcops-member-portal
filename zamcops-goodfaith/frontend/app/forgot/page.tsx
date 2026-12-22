"use client";
import { useRouter } from "next/navigation";
import { AuthFrame } from "@/components/AuthFrame";
import { ForgotForm } from "@/components/ForgotForm";
import { SessionProvider, useSession } from "@/lib/session";

function Form() {
  const { adopt } = useSession();
  const router = useRouter();
  return <ForgotForm onSignedIn={async () => { await adopt(); router.replace("/home"); }} />;
}
export default function ForgotPage() {
  return <SessionProvider><AuthFrame title="Your music, your account."><Form /></AuthFrame></SessionProvider>;
}
