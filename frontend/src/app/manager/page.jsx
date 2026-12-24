"use client";

import RoleGuard from "@/components/RoleGuard";
import WorkflowWorkspace from "@/components/WorkflowWorkspace";

export default function ManagerPage() {
  return (
    <RoleGuard allowedRoles={["HIRING_MANAGER", "HR_ADMIN"]}>
      <WorkflowWorkspace mode="manager" />
    </RoleGuard>
  );
}
