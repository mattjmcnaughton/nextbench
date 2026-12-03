import type { Meta, StoryObj } from "@storybook/react-vite";
import {
  EditorWithVisibility,
  ProfileSettings,
  PublicNotFound,
  PublicProfilePage,
  PublicProjectPage,
  projects,
} from "./mockups";

const meta = {
  title: "Mockups/Public profile",
  parameters: {
    docs: {
      description: {
        component:
          "Static mockups for the public profile scoping doc. Synthetic data; not wired to the API.",
      },
    },
  },
} satisfies Meta;
export default meta;
type Story = StoryObj<typeof meta>;
const phone = { viewport: { value: "phone", isRotated: false } };

/** `/@samrivera`: Full and Summary projects in the owner's order; Private ones are absent. */
export const Profile: Story = { render: () => <PublicProfilePage /> };
export const ProfilePhone: Story = { render: () => <PublicProfilePage />, globals: phone };
/** Profile on, but every project is still Private. */
export const ProfileNothingShared: Story = {
  render: () => (
    <PublicProfilePage list={projects.map((p) => ({ ...p, visibility: "private" as const }))} />
  ),
};

/** `/@samrivera/projects/lantern`: only Full projects have a page. */
export const FullProject: Story = { render: () => <PublicProjectPage /> };
export const FullProjectPhone: Story = { render: () => <PublicProjectPage />, globals: phone };

/** Unknown handle, profile off, or a Private/Summary project: one identical page. */
export const NotFound: Story = { render: () => <PublicNotFound /> };

export const EditorFull: Story = { render: () => <EditorWithVisibility project={projects[0]} /> };
export const EditorSummary: Story = {
  render: () => <EditorWithVisibility project={projects[2]} />,
};
export const EditorPrivate: Story = {
  render: () => <EditorWithVisibility project={projects[1]} />,
};
export const EditorProfileOff: Story = {
  render: () => <EditorWithVisibility project={projects[0]} profileOn={false} />,
};
export const EditorPhone: Story = {
  render: () => <EditorWithVisibility project={projects[0]} />,
  globals: phone,
};

export const SettingsNew: Story = { render: () => <ProfileSettings state="new" /> };
export const SettingsOn: Story = { render: () => <ProfileSettings state="on" /> };
export const SettingsOff: Story = { render: () => <ProfileSettings state="off" /> };
