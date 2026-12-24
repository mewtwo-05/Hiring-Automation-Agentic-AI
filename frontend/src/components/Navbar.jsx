"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Layers, LogOut, LogIn, UserPlus } from "lucide-react";
import { useAuth } from "@/context/AuthContext";

const ROLE_BADGE = {
  CANDIDATE: "bg-sky-50 border-sky-200 text-sky-800",
  HIRING_MANAGER: "bg-indigo-50 border-indigo-200 text-indigo-800",
  HR_ADMIN: "bg-amber-50 border-amber-200 text-amber-800",
};

export default function Navbar() {
  const { user, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();

  const handleLogout = async () => {
    await logout();
    router.push("/login");
  };

  const navLinks = [];
  if (!user || user.role === "CANDIDATE") {
    navLinks.push({ href: "/jobs", label: "Open Jobs" });
  }
  if (user?.role === "CANDIDATE") {
    navLinks.push({ href: "/my-applications", label: "My Applications" });
  }
  if (user?.role === "HIRING_MANAGER" || user?.role === "HR_ADMIN") {
    navLinks.push({ href: "/manager", label: "Manager Console" });
  }
  if (user?.role === "HR_ADMIN") {
    navLinks.push({ href: "/hr", label: "HR Ops Console" });
    navLinks.push({ href: "/jobs", label: "Public Careers" });
  }

  return (
    <header className="bg-white border-b border-slate-200 px-4 sm:px-6 py-3 sticky top-0 z-40">
      <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-5">
          <Link href="/" className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-indigo-600 text-white flex items-center justify-center">
              <Layers className="w-4 h-4" />
            </div>
            <div>
              <div className="text-sm sm:text-base font-bold text-slate-900 leading-tight">
                Agentic AI Hiring Automation
              </div>
              <div className="text-xs text-slate-500 hidden sm:block">
                LangGraph + FastAPI + PostgreSQL (pgvector)
              </div>
            </div>
          </Link>

          <nav className="flex items-center gap-1 overflow-x-auto whitespace-nowrap">
            {navLinks.map((link) => {
              const active = pathname === link.href || pathname.startsWith(`${link.href}/`);
              return (
                <Link
                  key={link.href}
                  href={link.href}
                  className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
                    active
                      ? "bg-indigo-50 text-indigo-700"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                  }`}
                >
                  {link.label}
                </Link>
              );
            })}
          </nav>
        </div>

        <div className="flex items-center gap-2 text-xs">
          {user ? (
            <>
              <div className="hidden sm:flex items-center gap-2">
                <span className="font-medium text-slate-700">{user.full_name}</span>
                <span
                  className={`px-2 py-0.5 rounded-full border font-semibold ${
                    ROLE_BADGE[user.role] || "bg-slate-100 text-slate-700"
                  }`}
                >
                  {user.role}
                </span>
              </div>
              <button
                onClick={handleLogout}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-700 font-medium hover:bg-slate-50"
              >
                <LogOut className="w-3.5 h-3.5" />
                Sign Out
              </button>
            </>
          ) : (
            <>
              <Link
                href="/login"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-700 font-medium hover:bg-slate-50"
              >
                <LogIn className="w-3.5 h-3.5" />
                Sign In
              </Link>
              <Link
                href="/register"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 text-white font-semibold hover:bg-indigo-700"
              >
                <UserPlus className="w-3.5 h-3.5" />
                Register
              </Link>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
