import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"

import { MetricsService } from "@/client"
import { requirePermission } from "@/hooks/useAuth"

export const Route = createFileRoute("/_layout/metrics")({
  component: Metrics,
  beforeLoad: () => requirePermission("metrics:read"),
  head: () => ({
    meta: [
      {
        title: "Metrics - FastAPI Template",
      },
    ],
  }),
})

function Metrics() {
  const { data } = useQuery({
    queryKey: ["metrics"],
    queryFn: async () => (await MetricsService.readMetrics()).data,
  })

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Metrics</h1>
        <p className="text-muted-foreground">Users by role</p>
      </div>
      {data ? (
        <ul>
          <li>Total users: {data.total}</li>
          <li>Active users: {data.active}</li>
          {Object.entries(data.by_role).map(([role, count]) => (
            <li key={role} className="capitalize">
              {role}: {count}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-muted-foreground">Loading...</p>
      )}
    </div>
  )
}
