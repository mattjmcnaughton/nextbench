import type { Meta, StoryObj } from "@storybook/react-vite";
import type { ReactNode } from "react";
import type { ProfileSettings, Project, PublicProfile } from "../lib/api";
import { ProfileSettingsForm } from "./ProfileSettings";
import { ProjectEditor } from "./ProjectEditor";
import { ProfileView, ProjectView, PublicNotFound } from "./PublicProfile";

// Synthetic data only.
const profile: PublicProfile = {
  owner: { handle: "samrivera", display_name: "Sam Rivera" },
  projects: [
    {
      id: "lantern",
      name: "Lantern",
      stage: "Improving",
      summary: "A reading queue that turns saved articles into a weekly digest.",
      repository_url: "https://github.com/example/lantern",
      visibility: "full",
      direction:
        "Make the digest worth opening: better grouping by theme, and a quieter email that links back instead of inlining everything.",
      next_steps: [
        { text: "Group digest items by theme", due_on: "2026-12-06" },
        { text: "Draft the plain-text email layout", due_on: null },
        { text: "Try a Sunday-evening send time", due_on: "2026-12-13" },
        { text: "Write the unsubscribe flow", due_on: null },
      ],
      recently_done: [
        { text: "Ship RSS import for Feedly exports", completed_on: "2026-11-28" },
        { text: "Fix duplicate saves from the share sheet", completed_on: "2026-11-21" },
      ],
    },
    {
      id: "tidepool",
      name: "Tidepool",
      stage: "Pre-release",
      summary: "Shared grocery lists that sort themselves by store aisle.",
      repository_url: "https://github.com/example/tidepool",
      visibility: "summary",
    },
    {
      id: "quarry",
      name: "Quarry",
      stage: "Incubator",
      summary: "A command-line tool for asking questions of a folder of CSV files.",
      repository_url: "https://github.com/example/quarry",
      visibility: "full",
      direction: "Prove the core loop on real exports before adding any UI.",
      next_steps: [{ text: "Load a folder of CSVs into one session", due_on: null }],
      recently_done: [],
    },
  ],
};

const project = (visibility: Project["visibility"]): Project => ({
  id: `lantern-${visibility}`,
  name: "Lantern",
  stage: "Improving",
  summary: "A reading queue that turns saved articles into a weekly digest.",
  repository_url: "https://github.com/example/lantern",
  direction: "Make the digest worth opening.",
  notes: "Pricing thoughts, people to ask, half-ideas.",
  visibility,
  position: 0,
  next_steps: [],
});

const noop = async () => true;
const on: ProfileSettings = {
  handle: "samrivera",
  public_display_name: "Sam Rivera",
  profile_public: true,
};
const off: ProfileSettings = { ...on, profile_public: false };
const unclaimed: ProfileSettings = {
  handle: null,
  public_display_name: null,
  profile_public: false,
};

function Frame({ children, width = 560 }: { children: ReactNode; width?: number }) {
  return (
    <div style={{ maxWidth: width, padding: 28 }}>
      <section className="panel">{children}</section>
    </div>
  );
}

const meta = { title: "Screens/Public profile" } satisfies Meta;
export default meta;
type Story = StoryObj<typeof meta>;
const phone = { viewport: { value: "phone", isRotated: false } };

/** `/@samrivera`: Full and Summary projects in the owner's order. */
export const Profile: Story = { render: () => <ProfileView profile={profile} /> };
export const ProfilePhone: Story = { ...Profile, globals: phone };
export const ProfileNothingShared: Story = {
  render: () => <ProfileView profile={{ ...profile, projects: [] }} />,
};
/** Only Full projects have their own page. */
export const FullProject: Story = {
  render: () => <ProjectView owner={profile.owner} project={profile.projects[0]} />,
};
export const FullProjectPhone: Story = { ...FullProject, globals: phone };
/** Unknown handle, profile off, or a Private/Summary project. */
export const NotFound: Story = { render: () => <PublicNotFound /> };

const editor =
  (visibility: Project["visibility"], settings = on) =>
  () => (
    <Frame>
      <ProjectEditor
        project={project(visibility)}
        stages={["Improving"]}
        command={noop}
        profile={settings}
      />
    </Frame>
  );
export const EditorFull: Story = { render: editor("full") };
export const EditorSummary: Story = { render: editor("summary") };
export const EditorPrivate: Story = { render: editor("private") };
export const EditorProfileOff: Story = { render: editor("full", off) };
export const EditorNoHandle: Story = { render: editor("full", unclaimed) };
export const EditorPhone: Story = { render: editor("full"), globals: phone };

const settings = (initial: ProfileSettings, error?: string) => () => (
  <Frame width={620}>
    <div className="detail-inner">
      <h2>Public profile</h2>
      <ProfileSettingsForm
        initial={initial}
        projects={["full", "full", "summary", "private"].map((visibility) => ({
          visibility: visibility as Project["visibility"],
        }))}
        error={error}
        onSave={() => {}}
      />
    </div>
  </Frame>
);
export const SettingsNew: Story = { render: settings(unclaimed) };
export const SettingsOn: Story = { render: settings(on) };
export const SettingsOff: Story = { render: settings(off) };
export const SettingsHandleTaken: Story = {
  render: settings(unclaimed, "That handle is already taken."),
};
