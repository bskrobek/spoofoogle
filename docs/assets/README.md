# README artwork

Dashboard images are captures of the actual panel in Chromium with synthetic data. Timings are illustrative, not benchmarks. No real device names, network configuration, recordings, credentials or conversations are used.

To regenerate screenshots from a development checkout:

```sh
npm ci
npx playwright-core install chromium
python tools/make_ui_fixture.py --output runtime/ui-test-fixtures.json
node tools/capture_readme.cjs runtime/ui-test-fixtures.json
```

Fixture generation needs the application's Python dependencies. Capturing uses local mock API responses and blocks external browser requests. These development tools are not needed to install or run Spoofoogle. Diagrams use GitHub's built-in Mermaid rendering.

The logo was created with the built-in image generation tool and refined for contrast on light and dark GitHub pages. Prompt set:

1. Create an original Spoofoogle logo: a friendly abstract speech-wave spirit shaped subtly like an S, evoking voice and a connected home. Mint and teal, flat vector-like graphic, exact Spoofoogle wordmark in rounded sans serif beside the symbol. Wide composition, generous spacing, transparent background. No Google logo or brand colors, device trademarks, slogan, mockup or watermark.
2. Preserve the symbol and wordmark shape and spelling. Change the wordmark to off-white #e5eee7 and the background to solid charcoal #101713. Keep horizontal composition, generous padding, and the complete logo within frame.

Artwork is included with the project's MIT-licensed source. Third-party product names remain their respective owners' trademarks.
