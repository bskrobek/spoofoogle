# README artwork

Dashboard images are captures of the actual panel in Chromium with synthetic data. Timings are illustrative, not benchmarks. Captures are examples, not an exact reference for every current setup card; the first-run guide describes the current preparation flow. No real device names, network configuration, recordings, credentials or conversations are used.

To regenerate screenshots from a development checkout:

```sh
npm ci
npx playwright-core install chromium
python tools/make_ui_fixture.py --output runtime/ui-test-fixtures.json
node tools/capture_readme.cjs runtime/ui-test-fixtures.json
```

Fixture generation needs the application's Python dependencies. Capturing uses local mock API responses and blocks external browser requests. These development tools are not needed to install or run Spoofoogle. Regenerate the readable, scalable EN/PL diagrams with `node tools/build_readme_diagram.cjs`.

The logo was created with the built-in image generation tool and refined for contrast on light and dark GitHub pages. Prompt set:

1. Create an original Spoofoogle logo: a friendly abstract speech-wave spirit shaped subtly like an S, evoking voice and a connected home. Mint and teal, flat vector-like graphic, exact Spoofoogle wordmark in rounded sans serif beside the symbol. Wide composition, generous spacing, transparent background. No Google logo or brand colors, device trademarks, slogan, mockup or watermark.
2. Preserve the symbol and wordmark shape and spelling. Change the wordmark to off-white #e5eee7 and the background to solid charcoal #101713. Keep horizontal composition, generous padding, and the complete logo within frame.
3. For the panel's `app/panel/logo-mark.png`, extract only the existing mint/teal S-shaped friendly voice spirit, small house and sound rays; remove the wordmark and dark canvas. Preserve the design, colors, face and proportions. Center the symbol with safe padding on a genuinely transparent square background, with no text or added elements. This variant was also made with the built-in image generation tool.

Artwork is included with the project's MIT-licensed source. Third-party product names remain their respective owners' trademarks.

The diagrams show the local Codex/API client separately from cloud AI and list all three providers. Demo speaker names, IPs, firmware labels, activity and successful setup states are constructed fixtures, not a capture of a household or proof of a particular firmware/backend. Screenshot capture serves the current onboarding bundle and marks the synthetic wizard complete to show the dashboard.
