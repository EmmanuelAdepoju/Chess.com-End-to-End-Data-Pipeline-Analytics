import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/inter/600.css";
import "@fontsource/space-grotesk/500.css";
import "@fontsource/space-grotesk/700.css";

// Same look as the "Chess Wrapped slides" design canvas, scaled 405 -> 1080 wide.
export const theme = {
  bg: "#101114",
  card: "#1A1C22",
  line: "#343743",
  text: "#F3EFE6",
  soft: "#C9CCD6",
  muted: "#A9ADBA",
  accent: "#FFB547",
  blue: "#7C9CFF",
  green: "#5FD3A3",
  orange: "#FF8A5C",
  ink: "#1B1204",
  display: "'Space Grotesk', sans-serif",
  body: "Inter, sans-serif",
};

export const VIDEO = { width: 1080, height: 1920, fps: 30 };

// Printed on the closing card, so a shared video says where it came from.
// Change it when the site moves to its own domain.
export const SITE = "chess-wrapped.web.app";
