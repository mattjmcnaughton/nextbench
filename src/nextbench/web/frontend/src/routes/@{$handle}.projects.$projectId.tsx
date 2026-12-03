import { createFileRoute } from "@tanstack/react-router";
import { PublicProjectPage } from "../components/PublicProfile";

// A Full project's public page; Summary and Private projects show the 404.
export const Route = createFileRoute("/@{$handle}/projects/$projectId")({
  component: function ProjectRoute() {
    const { handle, projectId } = Route.useParams();
    return <PublicProjectPage handle={handle} projectId={projectId} />;
  },
});
