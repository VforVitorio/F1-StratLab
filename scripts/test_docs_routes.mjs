import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const root = new URL("../", import.meta.url);
let markedOptions;
const marked = {
  Renderer: class {},
  setOptions(options) { markedOptions = options; },
};
const context = {
  location: { pathname: "/", hash: "" },
  window: {
    PAGE_MAP: {
      home: {},
      architecture: {},
      setup: {},
      pitwall: {},
      "multi-agent": {},
      "arcade-strategy-pipeline": {},
    },
    addEventListener() {},
    marked,
  },
  React: { useState() {}, useEffect() {}, useCallback() {}, useRef() {}, createElement() {} },
  marked,
  ReactDOM: { createRoot() { return { render() {} }; } },
  document: { getElementById() { return {}; }, addEventListener() {} },
};
vm.createContext(context);

for (const path of ["docs/app/main.js", "docs/app/markdown.js"]) {
  vm.runInContext(readFileSync(new URL(path, root), "utf8"), context, { filename: path });
}

const cases = [
  ["/", "#/setup#native-telemetry-with-a-chatgpt-plan", "setup", "native-telemetry-with-a-chatgpt-plan"],
  ["/setup/", "#native-telemetry-with-a-chatgpt-plan", "setup", "native-telemetry-with-a-chatgpt-plan"],
  ["/multi-agent/", "#what-the-monte-carlo-actually-scores", "multi-agent", "what-the-monte-carlo-actually-scores"],
  ["/setup/", "", "setup", null],
  ["/", "", "home", null],
];

for (const [pathname, hash, slug, heading] of cases) {
  context.location.pathname = pathname;
  context.location.hash = hash;
  const route = JSON.parse(JSON.stringify(context.parseHash()));
  assert.deepEqual(route, { slug, openGraph: false, heading });
}

context.location.pathname = "/architecture/";
context.location.hash = "";
context.configureMarked();
let heading = markedOptions.renderer.heading("Where to go next", 2, "Where to go next");
assert.match(heading, /href="#\/architecture#where-to-go-next"/);
context.location.pathname = "/setup/";
context.configureMarked();
heading = markedOptions.renderer.heading("Native Telemetry with a ChatGPT plan", 2, "Native Telemetry with a ChatGPT plan");
assert.match(heading, /href="#\/setup#native-telemetry-with-a-chatgpt-plan"/);

console.log(`Checked ${cases.length} routes and two page-specific anchor permalinks.`);
