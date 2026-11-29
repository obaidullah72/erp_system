# Workspace loading screen — visual QA

## Target and evidence

- Source visual: the user's **second attached image** in this conversation, 1672 × 941 pixels. The source is available inline; no local source-image path was supplied.
- Implementation: `frontend/test-results/auth-loading-full-screen-l-fa25c-e-size-and-scales-to-mobile/workspace-loading-reference.png`.
- Comparison viewport: 1672 × 941 CSS pixels, device scale factor 1; screenshot 1672 × 941 pixels. No browser chrome or density conversion.
- State: signed in, preparing the workspace. The screenshot uses the production component in `frontend/tests/visual/workspace-loader.html`, with reduced motion for a repeatable animation frame.
- Additional captures in the same directory: dark desktop, light 390 × 844 mobile, and dark 320 × 740 mobile.
- Full-view comparison: the attached source and rendered implementation were inspected at matching dimensions for composition, branding, loader, progress row, and footer. Logo, text, and status icons are readable at this size, so separate region crops were unnecessary. Icons were separately inspected at 512 pixels and checked at all export sizes.

## Findings and iteration history

1. **[P1, resolved] Loading state enclosed in a login card.** The source uses an open full-screen composition. Loading now removes the surrounding auth-card presentation, keeps the form intact for failed-login recovery, and uses a full-viewport branded screen.
2. **[P2, resolved] Initial raster icon export clipped the mark.** Removed root SVG padding and expanded the library icon's viewBox. Regenerated and inspected all PNGs and ICO. The 512px logo bounds are (80, 80)–(432, 432); every export has clear padding on all edges.
3. **[P3, accepted] Background wave contours and ring highlights differ slightly.** The background is a newly generated asset, and the animated rings use library icons. The teal/off-white palette, corner placement, open center, and overall hierarchy follow the source.

## Required fidelity surfaces

- **Typography:** existing app sans-serif stack, 52px desktop brand, 36px main message, 25px supporting message, 18px progress labels. Clear mobile wrapping; no truncation.
- **Spacing/layout:** centered brand lockup above the circular loader, then message, progress, and footer. No loading card. Mobile progress becomes vertical to preserve readability and avoid horizontal overflow.
- **Colors:** teal marks and active states; muted blue-gray secondary text; pale mint background. Dark mode uses a deep teal surface with lighter text.
- **Image/icon quality:** generated background saved as `frontend/public/images/workspace-loading-background.webp` (about 23 KB). Brand mark and rings use Lucide assets; the radial canvas preserves the user's supplied animation. Favicon, Apple touch icon, and 192/512px app icons share the same mark.
- **Copy/content:** the main message follows the source. Supporting text describes opening the workspace. The final progress label is deliberately `Ready to work`, rather than implying a separate setup process. Progress follows real authentication state; no simulated completion timer.

## Interaction and technical verification

- Real isolated API login, reload/refresh, logout, and invalid-credential recovery passed.
- Loading remains visible during pending requests; failed requests restore the populated form.
- Light/dark form, password visibility, mobile layout, and reduced-motion behavior checked.
- Visual fixture reported no browser page errors.
- 19 unit tests and 5 browser tests passed; lint and production build passed.
- All configured favicon/manifest URLs returned image assets; PNG dimensions and logo padding were verified. ICO decoded successfully.
- Existing production-build large-chunk warning remains outside this visual change.

## Asset provenance

Background generated with the built-in image generation tool, then encoded as WebP. Prompt: “Seamless full-screen web application loading background, landscape 16:9, nearly white cool mint field with soft diffuse mint shading. Broad smooth translucent aqua/teal ribbon waves confined to upper-left and lower-right corners; thin delicate teal contours. Keep central 75% open and almost white for UI. Flat airy professional vector-like gradients. No text, logo, circles, loader, UI, watermark, texture, or 3D gloss.”

## Implementation checklist

- [x] Full-screen source-inspired composition
- [x] Actual authentication-stage progress
- [x] Responsive and reduced-motion support
- [x] Shared brand mark, favicon, Apple touch and app icons
- [x] Real browser flow and visual checks

final result: passed
