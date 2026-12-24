"use client";

import RoleGuard from "@/components/RoleGuard";
import WorkflowWorkspace from "@/components/WorkflowWorkspace";

export default function HrPage() {
  return (
    <RoleGuard allowedRoles={["HR_ADMIN"]}>
      <WorkflowWorkspace mode="hr" />
    </RoleGuard>
  );
}
