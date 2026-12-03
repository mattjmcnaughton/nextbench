import type { StorybookConfig } from "@storybook/react-vite";

// Storybook builds with the app's own vite.config.ts.
const config: StorybookConfig = {
  framework: "@storybook/react-vite",
  stories: ["../src/**/*.stories.@(ts|tsx)"],
  core: { disableTelemetry: true },
};
export default config;
