"use client";

import { useParams } from "next/navigation";
import RoleGuard from "@/components/RoleGuard";
import WorkflowWorkspace from "@/components/WorkflowWorkspace";
import { useAuth } from "@/context/AuthContext";

function WorkflowDetailInner() {
  const params = useParams();
  const { user } = useAuth();
  const reqId = typeof params?.req_id === "string" ? params.req_id : null;
  return <WorkflowWorkspace mode={user?.role === "HR_ADMIN" ? "hr" : "manager"} initialReqId={reqId} />;
}

export default function WorkflowDetailPage() {
  return (
    <RoleGuard allowedRoles={["HIRING_MANAGER", "HR_ADMIN"]}>
      <WorkflowDetailInner />
    </RoleGuard>
  );
}
