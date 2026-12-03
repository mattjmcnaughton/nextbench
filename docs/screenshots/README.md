# Screenshots

The README screenshots were captured on December 2, 2026 from the production
frontend build running locally against the synthetic demo portfolio
(`python -m nextbench.demo`, see the [README](../../README.md)). Two API keys,
"Claude Desktop" and "Codex on my laptop", were created in Settings for the
settings capture. They contain no real project data. Retake them from the same
fixture when a screen changes; never capture them from a real portfolio.

- `landing.png`: the signed-out homepage with demo mode off, 1280 × 800.
- `portfolio.png`: Portfolio with Canopy open, 1280 × 1500.
- `weekly.png`: Weekly checklist, 1280 × 900, scrolled to the checklist.
- `settings.png`: Settings & access, 1280 × 900, scrolled to the panels.

All are 2x captures from Chromium with metadata stripped and colors reduced to
256 (`magick in.png -strip -colors 256 PNG8:out.png`).
