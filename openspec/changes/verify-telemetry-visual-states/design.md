# Design

## Context

`documents/audits/assessments/testing-qa.md:245-248` gives the seven counts and capture settings. Telemetry's `docs/migration/MIGRATION_PLAN.md:156-161` describes interactions but assigns four slots each to comparison and chat. Use QA's explicit three and five. The missing `SCREENS.md` and `live_*.png` prevent exact name or state parity. All IDs and recipes below are inferred working names, never recovered filenames.

Under Telemetry's `docs/migration/streamlit-reference/`, compare `st_1_Home.png` with /, `st_2_Strategy.png` with /strategy, `st_3_Race_Analysis.png` with /race, `st_4_Model_Lab.png` with /lab, `st_5_Comparison.png` with /comparison and `st_6_AI_Chat.png` with /chat manually. Home and Dashboard are distinct. These six references supply no pixel thresholds. If originals surface, reconcile aliases and document remaining gaps.

## Goals / Non-Goals

Exercise 37 distinct visible outcomes on the production SPA. Leave production code, live services, desktop windows, extra browser matrices and redesigns outside #1407.

## Decisions

Use `webapp/src/app/router.tsx` and the corresponding `features/*/*Page.tsx` as entry points. Verify each row against the rendered view before accepting it. Scroll the relevant panel into view deterministically. Each ID identifies one viewport image.

| ID | Route | Action and visible checkpoint |
| --- | --- | --- |
| chat-empty | /chat | Open a fresh chat with prompt suggestions |
| chat-running | /chat | Hold a fixture response at a known stage with Stop visible |
| chat-result | /chat | Render a populated analyze_radio table response as a transcript, classification and confidence card |
| chat-failure | /chat | Return a tool error with explanatory text |
| chat-reports | /chat | Open ReportsPanel with a saved report |
| compare-empty | /comparison | Clear selections and show controls |
| compare-result | /comparison | Compare two drivers and show their fastest laps in the result banner |
| compare-replay | /comparison | Seek to midpoint and pause with circuit and channels visible |
| dash-empty | /dashboard | Select a session without drivers and show the prompt |
| dash-session | /dashboard | Select two drivers and show lap chart and circuit |
| dash-lap | /dashboard | Pick a non-fastest lap and show updated telemetry |
| lab-ready | /lab | Load context before the first run |
| lab-pace | /lab | Run Pace and show prediction |
| lab-tyre | /lab | Run Tyre and show stint result |
| lab-overtake | /lab | Select Overtake and show its probability |
| lab-safety | /lab | Select Safety car and show the alternate situation lens |
| lab-pit | /lab | Run Pit and show recommendation |
| lab-radio | /lab | Analyse a fixed message and show classification |
| lab-history | /lab | Complete two runs and show RunHistoryStrip |
| race-speed | /race | Select tyres and speed chart |
| race-fuel | /race | Select fuelAdj and verify adjusted series |
| race-adjustment | /race | Select regVsAdj and verify both series |
| race-rate | /race | Select rate and verify degradation plot |
| race-percent | /race | Select pct and verify percentage plot |
| race-gaps | /race | Select gaps and verify driver traces |
| race-windows | /race | Reveal populated strategic window cards |
| race-radio | /race | Select a recorded call and show its analysis |
| race-regs | /race | Ask a fixed question and show a cited answer |
| race-data | /race | Select dataset and show populated rows |
| strategy-input | /strategy | Set driver and lap range with controls visible |
| strategy-running | /strategy | Hold a fixed progress response and show the current step |
| strategy-decision | /strategy | Complete the run and show decision and confidence |
| strategy-pace | /strategy | Select pace and show agent metrics |
| strategy-tire | /strategy | Select tire and show cliff estimates |
| strategy-situation | /strategy | Select situation and show gap metrics |
| strategy-pit | /strategy | Select pit and show strategy details |
| theme-light | /dashboard | Repeat dash-session in light mode and assert the root theme |

The lab registry, race `lib/tyreChartKeys.ts`, strategy `components/AgentTabs.tsx` and `stores/ui.ts` supply current choices. Sol surface owners independently check each recipe against UI labels and typed API responses. Record any substitution and its evidence before review.

The current Chat renderer in `src/features/chat/components/TableResult.tsx` routes `analyze_radio` table results to a radio card. Exercise that real branch in chat-result rather than inventing a tool that reaches the generic table fallback. The six historical images show initial screens and cannot establish parity for populated results. Sticky headers can obscure preceding material when scrolling to lower panels. Review the selected panel in each image.

### Browser and data

Sol Runner verifies the candidate `@playwright/test@1.66.1` against `mcr.microsoft.com/playwright:v1.66.1-noble` on linux/amd64. Registry manifest digest `sha256:6e4815b5ff11cda4a541946976a4d75be8ad3aa034198628327e1e251067d79e` was observed for that platform. Pin both only after a successful pull, matching runner version, Chromium launch and preview smoke capture. If incompatible, verify a matching pair before generating any baseline. Use the same digest locally and in CI.

Run the frozen Bun build and serve dist on container loopback. Keep Linux dependencies isolated from host modules. Use fresh contexts, 1440x900, DPR 1, en-US, UTC, dark unless specified, dismissed first-use prompts, local fonts ready, reduced motion and disabled animations. Fix wall time and control replay frames after chart readiness. Assert visible data and settled canvas output before capture. Avoid sleeps and blanket masks.

Block service workers and unexpected network traffic. Fulfil API, polling and stream requests from small sanitized fixtures. Use `.tmp/check41/live.py` and `.tmp/replay-work/18137Q.json` as local navigation and shape examples only. Ship portable inputs without credentials or runtime reliance on scratch files.

### Baseline review

Use Playwright screenshot assertions with exact comparisons initially. Check manifest IDs against collected tests, completed results and PNG paths. Reject missing, duplicate, skipped or unexpected entries. Keep candidates separate, disable snapshot updates in verification and upload failure artifacts. After visual review, compare twice from fresh contexts, inject a test-only banner displacement, require the expected pixel failure, then remove it and rerun. Only then enable the same command under Telemetry's existing webapp path filter.

## Risks / Trade-offs

Exact comparison exposed Chromium edge raster differences in lab-radio, lab-overtake and lab-safety. The largest observed variation was three channel levels out of 255. A forced repaint still failed on 28 pixels in lab-radio. Use a 0.01 color threshold for those three images only, with zero differing pixels allowed above it. Keep the remaining 34 exact. Check sensitivity with a small high-contrast defect on lab-radio as well as a displaced strategy banner.

A frozen clock can stall chart rendering. Advance controlled frames before pausing. Resolve instability at source. Require independent Astra scrutiny for any narrow tolerance, masking, fixture drift or false pass. Preserve checksums and verify the owner-versioned set again before claiming CI coverage.
