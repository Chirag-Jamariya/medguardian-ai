"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { post, type Sex } from "@/lib/api";
import { Notice } from "@/components/ui";

export default function RegisterPage() {
  const router = useRouter();
  const [form, setForm] = useState({ display_name: "", email: "", password: "", confirm: "", birth_date: "", sex: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (form.password.length < 10) return setError("Use a password of at least 10 characters.");
    if (form.password !== form.confirm) return setError("The two passwords do not match.");
    if (!form.sex) return setError("Choose the sex recorded in your medical record.");
    setBusy(true);
    try {
      await post("/auth/register", {
        email: form.email,
        password: form.password,
        display_name: form.display_name || null,
        birth_date: form.birth_date,
        sex: form.sex as Sex,
      });
      router.replace("/health?welcome=1");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed.");
      setBusy(false);
    }
  }

  const today = new Date().toISOString().slice(0, 10);
  return (
    <>
      <h1 className="page-title">Create your account</h1>
      <p className="mt-2 text-ink-soft">
        Already registered?{" "}
        <Link href="/login" className="font-semibold text-action underline-offset-2 hover:underline">Sign in</Link>
      </p>
      <form onSubmit={submit} className="mt-8 space-y-5">
        {error && <Notice tone="error">{error}</Notice>}
        <div>
          <label htmlFor="name" className="label">Name <span className="font-normal text-ink-soft">(optional)</span></label>
          <input id="name" autoComplete="name" className="field" value={form.display_name} onChange={set("display_name")} />
        </div>
        <div>
          <label htmlFor="email" className="label">Email</label>
          <input id="email" type="email" autoComplete="email" required className="field" value={form.email} onChange={set("email")} />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="dob" className="label">Date of birth</label>
            <input id="dob" type="date" required max={today} min="1900-01-01" className="field" value={form.birth_date}
                   onChange={set("birth_date")} />
          </div>
          <div>
            <label htmlFor="sex" className="label">Sex in medical record</label>
            <select id="sex" required className="field" value={form.sex} onChange={set("sex")}>
              <option value="">Choose…</option>
              <option value="F">Female</option>
              <option value="M">Male</option>
            </select>
          </div>
        </div>
        <p className="text-sm text-ink-soft">
          The model uses age and recorded sex as inputs, so both are required.
        </p>
        <div>
          <label htmlFor="pw" className="label">Password</label>
          <input id="pw" type="password" autoComplete="new-password" required minLength={10} className="field"
                 value={form.password} onChange={set("password")} aria-describedby="pw-hint" />
          <p id="pw-hint" className="mt-1 text-sm text-ink-soft">At least 10 characters.</p>
        </div>
        <div>
          <label htmlFor="pw2" className="label">Confirm password</label>
          <input id="pw2" type="password" autoComplete="new-password" required className="field" value={form.confirm}
                 onChange={set("confirm")} />
        </div>
        <button type="submit" className="btn-primary w-full" disabled={busy}>
          {busy ? "Creating account…" : "Create account"}
        </button>
      </form>
    </>
  );
}
