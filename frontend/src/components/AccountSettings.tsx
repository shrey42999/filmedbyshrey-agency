"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Alert, Button, Card, ErrorList, Field, Input } from "./ui";

export default function AccountSettings({ deletionCopy }: { deletionCopy: string }) {
  const { me, refresh } = useSession();
  const [pw, setPw] = useState({ current_password: "", new_password: "" });
  const [pwErr, setPwErr] = useState<any>(null);
  const [pwOk, setPwOk] = useState(false);
  const [sent, setSent] = useState(false);
  const [delDone, setDelDone] = useState("");
  return (
    <>
      <Card className="mt-6">
        <h2 className="text-xl">Email</h2>
        <p className="mt-2 text-[15px]">{me?.email} {me?.email_verified ? <span className="text-forest">· verified</span> : <span className="text-muted">· not verified</span>}</p>
        {!me?.assisted && !me?.email_verified && (sent ? <p className="mt-3 text-sm text-forest">Verification link sent. Check your inbox.</p> : <Button className="mt-3" size="sm" variant="outline" onClick={async () => { await api("/auth/verify-email", { body: { resend: true } }); setSent(true); }}>Send verification link</Button>)}
      </Card>
      {me?.assisted ? <p className="mt-5 text-sm text-muted">Only the account owner can verify their email, change their password or request account deletion.</p> : <>
      <Card className="mt-5">
        <h2 className="text-xl">Change password</h2>
        <form className="mt-4 grid max-w-xl gap-4" onSubmit={async (e) => { e.preventDefault(); setPwErr(null); setPwOk(false); try { await api("/auth/password-change", { body: pw }); setPwOk(true); setPw({ current_password: "", new_password: "" }); } catch (x) { setPwErr(x); } }}>
          <ErrorList error={pwErr} />
          {pwOk && <Alert tone="success">Password changed.</Alert>}
          <Field label="Current password" id="cpw"><Input id="cpw" type="password" autoComplete="current-password" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} /></Field>
          <Field label="New password" id="npw"><Input id="npw" type="password" autoComplete="new-password" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} /></Field>
          <div><Button type="submit" variant="outline">Change password</Button></div>
        </form>
      </Card>
      <Card className="mt-5">
        <h2 className="text-xl">Delete account</h2>
        <p className="mt-2 text-[15px] text-muted">{deletionCopy}</p>
        {delDone ? <div className="mt-3"><Alert tone="success">{delDone}</Alert></div> : (
          <Button className="mt-4" variant="outline" onClick={async () => { if (!confirm("Request deletion of your account?")) return; const r = await api("/auth/deletion-request", { method: "POST" }); setDelDone(r.detail || "Deletion requested."); refresh(); }}>Request account deletion</Button>
        )}
      </Card>
      </>}
    </>
  );
}
