import { createFileRoute } from "@tanstack/react-router";

import { HuntDashboard } from "@/components/hunt/hunt-dashboard";

export const Route = createFileRoute("/")({
  head: () => ({
    meta: [
      { title: "Hunt — Job search command center" },
      {
        name: "description",
        content: "A focused command center for tracking jobs, applications, and outreach.",
      },
      { property: "og:title", content: "Hunt — Job search command center" },
      {
        property: "og:description",
        content: "A focused command center for tracking jobs, applications, and outreach.",
      },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: HuntDashboard,
});