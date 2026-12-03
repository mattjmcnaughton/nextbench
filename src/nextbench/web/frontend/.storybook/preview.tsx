import type { Preview } from "@storybook/react-vite";
import { MINIMAL_VIEWPORTS } from "storybook/viewport";
// The same global styles main.tsx loads.
import "../src/index.css";

const preview: Preview = {
  parameters: {
    layout: "fullscreen",
    viewport: {
      options: {
        phone: {
          name: "Phone (390 px)",
          styles: { width: "390px", height: "844px" },
          type: "mobile",
        },
        ...MINIMAL_VIEWPORTS,
      },
    },
  },
};
export default preview;
