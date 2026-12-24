"use client";

import { useEffect } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ShieldAlert } from "lucide-react";
import { homePathForRole, useAuth } from "@/context/AuthContext";

export default function RoleGuard({ allowedRoles, children }) {
  const { user, loading } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (!loading && !user) {
      router.replace(`/login?next=${encodeURIComponent(pathname || "/")}`);
    }
  }, [loading, user, router, pathname]);

  if (loading || !user) {
    return (
      <div className="max-w-3xl mx-auto px-4 py-12 text-center text-xs text-slate-500">
        Verifying session...
      </div>
    );
  }

  if (!allowedRoles.includes(user.role)) {
    return (
      <div className="max-w-lg mx-auto px-4 py-12">
        <div className="bg-white border border-rose-200 rounded-xl p-6 text-center space-y-3 shadow-sm">
          <ShieldAlert className="w-8 h-8 text-rose-600 mx-auto" />
          <h1 className="text-base font-bold text-slate-900">403 · Access Denied</h1>
          <p className="text-xs text-slate-600">
            Your signed-in role (<strong>{user.role}</strong>) is not authorized to open this workspace.
          </p>
          <Link
            href={homePathForRole(user.role)}
            className="inline-block px-4 py-2 rounded-lg bg-indigo-600 text-white text-xs font-semibold hover:bg-indigo-700"
          >
            Go to Your Workspace
          </Link>
        </div>
      </div>
    );
  }

  return children;
}
