"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { LogIn, Sparkles } from "lucide-react";
import { api } from "@/lib/api";
import { homePathForRole, useAuth } from "@/context/AuthContext";

function LoginForm() {
  const { login, user } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextPath = searchParams.get("next");

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [demoAccounts, setDemoAccounts] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (user) {
      router.replace(nextPath || homePathForRole(user.role));
    }
  }, [user, nextPath, router]);

  useEffect(() => {
    api
      .demoAccounts()
      .then((res) => {
        if (res.enabled) setDemoAccounts(res.accounts || []);
      })
      .catch(() => {});
  }, []);

  const performLogin = async (loginEmail, loginPassword) => {
    setBusy(true);
    setError("");
    try {
      const signedIn = await login(loginEmail, loginPassword);
      router.push(nextPath || homePathForRole(signedIn.role));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    await performLogin(email, password);
  };

  return (
    <main className="max-w-md mx-auto px-4 py-10 space-y-5">
      <div className="bg-white border border-slate-200 rounded-xl p-6 space-y-4 shadow-sm">
        <div className="space-y-1">
          <h1 className="text-lg font-bold text-slate-900">Sign In</h1>
          <p className="text-xs text-slate-500">
            Access your Candidate, Hiring Manager, or HR Operations workspace.
          </p>
        </div>

        {error && (
          <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-700 text-xs">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3 text-xs">
          <label className="block space-y-1">
            <span className="font-medium text-slate-700">Email</span>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm"
            />
          </label>
          <label className="block space-y-1">
            <span className="font-medium text-slate-700">Password</span>
            <input
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm"
            />
          </label>

          <button
            type="submit"
            disabled={busy}
            className="w-full inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-lg bg-indigo-600 text-white font-semibold hover:bg-indigo-700 disabled:opacity-50"
          >
            <LogIn className="w-4 h-4" />
            {busy ? "Signing in..." : "Sign In"}
          </button>
        </form>

        <div className="text-xs text-center text-slate-600 pt-1">
          New candidate?{" "}
          <Link href="/register" className="text-indigo-600 font-semibold hover:underline">
            Create a Candidate Account
          </Link>
        </div>
      </div>

      {demoAccounts.length > 0 && (
        <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-2.5 shadow-sm">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-800">
            <Sparkles className="w-4 h-4 text-indigo-600" />
            Academic Demo Quick Sign-In (Development Mode)
          </div>
          <div className="grid grid-cols-1 gap-2">
            {demoAccounts.map((acc) => (
              <button
                key={acc.email}
                type="button"
                disabled={busy}
                onClick={() => performLogin(acc.email, acc.password)}
                className="flex items-center justify-between px-3 py-2 rounded-lg border border-slate-200 bg-slate-50 hover:bg-indigo-50 hover:border-indigo-300 text-left text-xs transition"
              >
                <div>
                  <div className="font-semibold text-slate-900">{acc.full_name}</div>
                  <div className="text-slate-500 font-mono">{acc.email}</div>
                </div>
                <span className="px-2 py-0.5 rounded bg-white border border-slate-200 font-semibold text-indigo-700">
                  {acc.role}
                </span>
              </button>
            ))}
          </div>
        </div>
      )}
    </main>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={<div className="p-8 text-center text-xs text-slate-500">Loading login...</div>}>
      <LoginForm />
    </Suspense>
  );
}
