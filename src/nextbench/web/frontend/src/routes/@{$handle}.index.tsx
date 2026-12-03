import { createFileRoute } from "@tanstack/react-router";
import { PublicProfilePage } from "../components/PublicProfile";

// A public profile: readable without signing in, never sends the session.
export const Route = createFileRoute("/@{$handle}/")({
  component: function ProfileRoute() {
    const { handle } = Route.useParams();
    return <PublicProfilePage handle={handle} />;
  },
});
