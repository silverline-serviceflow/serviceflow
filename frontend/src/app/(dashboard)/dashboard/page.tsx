import { ApiStatusChecker } from "@/components/common/api-status-checker";
import { ModulePlaceholder } from "@/components/common/module-placeholder";

export default function DashboardPage() {
  return (
    <div className="space-y-6">
      <ModulePlaceholder
        title="Dashboard"
        description="Operational overview for Silverline ServiceFlow staff."
        jiraHint="Role-specific operational summaries once authentication and domain APIs are implemented."
      />
      <ApiStatusChecker />
    </div>
  );
}
