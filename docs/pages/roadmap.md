# Roadmap

> Full project timeline from the first legacy commit through the planned future. Shipped versions are solid entries; planned milestones carry a "Planned" badge; the side-repo ecosystem is treated separately at the bottom.

<style>
/* ── Roadmap timeline ── */
.rl-wrap {
  margin: 40px 0 0;
  padding: 0;
  list-style: none;
}

/* Vertical spine */
.rl-wrap { position: relative; }
.rl-wrap::before {
  content: "";
  position: absolute;
  left: 11px;
  top: 8px;
  bottom: 8px;
  width: 2px;
  background: linear-gradient(
    to bottom,
    var(--purple-600) 0%,
    rgba(108, 92, 231, 0.4) 65%,
    rgba(108, 92, 231, 0.12) 100%
  );
  border-radius: 2px;
}

.rl-item {
  position: relative;
  padding: 0 0 36px 44px;
  margin: 0;
}
.rl-item:last-child { padding-bottom: 0; }

/* Dot on spine */
.rl-dot {
  position: absolute;
  left: 3px;
  top: 6px;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  border: 2px solid var(--purple-600);
  background: var(--bg-0);
  box-shadow: 0 0 0 3px rgba(108, 92, 231, 0.18);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.rl-dot.done { background: var(--purple-600); }
.rl-dot.done::after {
  content: "";
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #fff;
}
.rl-dot.planned {
  border-color: var(--purple-400);
  border-style: dashed;
  background: var(--bg-1);
}
.rl-dot.side {
  border-color: rgba(255,255,255,0.2);
  border-style: dashed;
  background: var(--bg-1);
}

/* Card body */
.rl-card {
  background: var(--bg-3);
  border: 1px solid var(--divider);
  border-radius: var(--radius-md);
  padding: 16px 20px;
  transition: border-color 0.15s ease, background 0.15s ease;
}
.rl-card:hover { border-color: rgba(108,92,231,0.35); background: var(--bg-4); }
.rl-card.planned {
  background: rgba(108,92,231,0.04);
  border-color: rgba(108,92,231,0.2);
  border-style: solid;
}
.rl-card.side {
  background: rgba(255,255,255,0.02);
  border-color: rgba(255,255,255,0.08);
}

/* Card header row */
.rl-header {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 6px;
}
.rl-version {
  font-family: var(--font-mono);
  font-size: 13px;
  font-weight: 600;
  color: var(--accent-text);
  background: rgba(108,92,231,0.12);
  border: 1px solid rgba(108,92,231,0.22);
  padding: 2px 9px;
  border-radius: var(--radius-pill);
  white-space: nowrap;
}
.rl-date {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--fg-3);
  white-space: nowrap;
}
.rl-badge {
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  white-space: nowrap;
}
.rl-badge.done-badge {
  background: rgba(67,255,100,0.12);
  color: var(--success);
  border: 1px solid rgba(67,255,100,0.22);
}
.rl-badge.planned-badge {
  background: rgba(108,92,231,0.14);
  color: var(--accent-text);
  border: 1px solid rgba(108,92,231,0.28);
}
.rl-badge.side-badge {
  background: var(--tint-2);
  color: var(--fg-3);
  border: 1px solid var(--tint-4);
}

/* Title + summary */
.rl-title {
  font-family: var(--font-display);
  font-size: 16px;
  font-weight: 600;
  color: var(--fg-1);
  margin: 0 0 4px;
}
.rl-summary {
  font-size: 14px;
  line-height: 1.6;
  color: var(--fg-2);
  margin: 0;
}

/* Metric pills inside a card */
.rl-metrics {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 10px;
}
.rl-metric {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--fg-3);
  background: rgba(255,255,255,0.04);
  border: 1px solid var(--hairline);
  padding: 2px 8px;
  border-radius: var(--radius-pill);
}

/* Section dividers inside the list */
.rl-section-label {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--fg-3);
  margin: 36px 0 20px 44px;
}

/* Side-repo grid */
.rl-side-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 14px;
  margin: 8px 0 0;
}
.rl-side-card {
  background: rgba(255,255,255,0.025);
  border: 1px dashed rgba(255,255,255,0.12);
  border-radius: var(--radius-md);
  padding: 14px 16px;
}
.rl-side-card:hover { border-color: rgba(255,255,255,0.22); background: rgba(255,255,255,0.04); }
.rl-repo {
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 600;
  color: var(--fg-2);
  margin: 0 0 4px;
}
.rl-repo-desc {
  font-size: 13px;
  line-height: 1.5;
  color: var(--fg-3);
  margin: 0;
}
</style>

## Timeline

<p class="rl-section-label">Legacy phase</p>

<ul class="rl-wrap">

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v0.1 to v0.5</span>
      <span class="rl-date"><span class="sr-only">Date: </span>May 2025</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">Legacy integration and project setup</p>
    <p class="rl-summary">Third-year coursework iteration. Integrated the F1_Telemetry_Manager submodule, established the modular repository layout (<code>src/</code>, <code>notebooks/</code>, <code>data/</code>, <code>legacy/</code>), and verified seven FastAPI endpoint categories. A <code>legacy_version</code> branch preserves this work; active TFG development starts at v0.6.</p>
  </div>
</li>

</ul>

<p class="rl-section-label">Data and models</p>

<ul class="rl-wrap">

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v0.6.0</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-02-12</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">Data engineering pipeline</p>
    <p class="rl-summary">End-to-end pipeline from raw FastF1 telemetry to a clean, feature-rich dataset. Circuit clustering (K-Means k=4, 25 circuits), 48-column feature set over ~45,000 clean racing laps, and 2025 saved as a held-out test set. Dataset published to Hugging Face Hub.</p>
    <div class="rl-metrics">
      <span class="rl-metric">4 clusters</span>
      <span class="rl-metric">~45k laps</span>
      <span class="rl-metric">2023-2025</span>
    </div>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v0.7.0</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-03-05</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">ML foundation: lap time and tire degradation</p>
    <p class="rl-summary">First two production ML models. XGBoost delta-lap-time predictor (N06) and a Temporal Convolutional Network for tire degradation with MC Dropout uncertainty (N07-N10, per-compound fine-tuning on SOFT / MEDIUM / HARD).</p>
    <div class="rl-metrics">
      <span class="rl-metric">Pace MAE 0.4104 s</span>
      <span class="rl-metric">Tire MAE 0.708 s</span>
      <span class="rl-metric">MC Dropout N=50</span>
    </div>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v0.8.0 + v0.8.1</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-03-13</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">Extended ML models: overtake, safety car, pit stop, undercut</p>
    <p class="rl-summary">Four additional predictors. LightGBM overtake classifier on 28,494 labeled pairs (N11-N12), soft safety-car prior (N13-N14), HistGBT quantile regression for pit duration (N15), and LightGBM undercut success scorer (N16). The Causal TCN alternative (N12B) archived as a documented negative result.</p>
    <div class="rl-metrics">
      <span class="rl-metric">Overtake AUC-PR 0.5491</span>
      <span class="rl-metric">SC lift 1.67x</span>
      <span class="rl-metric">Pit MAE 0.487 s</span>
      <span class="rl-metric">Undercut AUC-ROC 0.7708</span>
    </div>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v0.8.2</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-03-22</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">NLP radio processing pipeline</p>
    <p class="rl-summary">Full team-radio NLP stack. Whisper ASR (N18), RoBERTa sentiment (N20, 0.84 accuracy), SetFit intent classification (N21, 5 classes), BERT-large NER for F1 entities (N22), deterministic RCM parser (N23). Unified inference entry point in N24 at GPU P95 latency of 59.4 ms.</p>
    <div class="rl-metrics">
      <span class="rl-metric">Sentiment 0.84</span>
      <span class="rl-metric">P95 59.4 ms GPU</span>
    </div>
  </div>
</li>

</ul>

<p class="rl-section-label">Agents and distribution</p>

<ul class="rl-wrap">

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v0.9.0</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-03-17</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">src/ extraction, CLI simulation, radio corpus</p>
    <p class="rl-summary">Seven agent entry points extracted to importable <code>src/agents/</code> modules. Headless CLI simulation (<code>f1-sim</code>) with Rich Live rendering and no-LLM mode. OpenF1 radio corpus pipeline (529 MP3s, 48 parquets) with Whisper JSON cache. Lazy Hugging Face data download on first run.</p>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v0.10.0</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-03-22</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">Multi-agent system: N25 to N31</p>
    <p class="rl-summary">Six LangGraph ReAct sub-agents coordinated by the N31 Strategy Orchestrator's three-layer pipeline: MoE-style dynamic routing, Monte Carlo simulation over 500 samples ranking four strategy candidates by risk-adjusted expected outcome, and LLM synthesis producing a 14-field <code>StrategyRecommendation</code>. Bahrain 2025 end-to-end demo.</p>
    <div class="rl-metrics">
      <span class="rl-metric">6 agents + 1 orchestrator</span>
      <span class="rl-metric">MC N=500</span>
      <span class="rl-metric">MoE routing</span>
    </div>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v0.11.0</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-03-30</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">RAG system over FIA regulations</p>
    <p class="rl-summary">Retrieval-augmented generation grounding strategic decisions in FIA Sporting Regulations 2023-2025. BGE-M3 embeddings (1024-dim), Qdrant local vector store, 2,279 indexed chunks. Exposed as the <code>query_rag_tool</code> LangChain tool imported by the orchestrator.</p>
    <div class="rl-metrics">
      <span class="rl-metric">2,279 chunks</span>
      <span class="rl-metric">BGE-M3 1024d</span>
      <span class="rl-metric">Scores 0.62-0.76</span>
    </div>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v0.1.1</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-04-09</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">R1: CLI wheel release</p>
    <p class="rl-summary">First distribution artifact. Wheel <code>f1_strat_manager-0.1.1-py3-none-any.whl</code> on GitHub Releases. Both <code>f1-strat</code> and <code>f1-sim</code> entry points verified. Installable via <code>uv tool install git+&lt;repo&gt;</code>.</p>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v0.12.0</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-04-15</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">Interfaces and distribution: FastAPI, Streamlit, Arcade</p>
    <p class="rl-summary">Wired the multi-agent system into the FastAPI backend and FastMCP. Streamlit pages for race analysis and live strategy cards with inline Plotly charts. Arcade MVP: three windows from one command (pyglet 2D replay, PySide6 strategy dashboard, live telemetry grid). Voice chat rewritten with Whisper ASR and edge-tts.</p>
    <div class="rl-metrics">
      <span class="rl-metric">3 surfaces</span>
      <span class="rl-metric">7 MCP tools</span>
      <span class="rl-metric">TCP 10 Hz stream</span>
    </div>
  </div>
</li>

</ul>

<p class="rl-section-label">Stable release</p>

<ul class="rl-wrap">

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v1.0.0</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-04-20</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">Final release: code freeze and three-surface distribution</p>
    <p class="rl-summary">First stable release. Consolidates the Arcade MVP, the full seven-model ML stack, and N25-N31 with FIA RAG into a single tagged production release. Three install paths: CLI wheel, <code>f1-arcade</code> via <code>uv tool install</code>, and Streamlit + FastAPI Docker Compose.</p>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v1.1.0</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-05-11</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">Benchmark suite and thesis evaluation</p>
    <p class="rl-summary">Four standalone benchmark scripts covering pace, Whisper latency, six sub-agent latency, and the NLP pipeline on CPU and GPU. N33 precision-recall sweeps for overtake, safety car, and undercut models. The shared <code>f1-eval rag</code> command evaluates the production retriever over 30 ground-truth queries. Full English localization of strategy notebooks.</p>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v1.2.0 to v1.3.1</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-05-12</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">Documentation site launch and custom domain</p>
    <p class="rl-summary">React docs site (plain <code>React.createElement</code> scripts, no JSX, no Babel, no build step) published under <code>docs.f1stratlab.com</code>. Full architecture pages, agent API reference, arcade quick-start, CI/CD narrative, and graph-based page discovery. Five drawio architecture diagrams. Brand theme aligned with the F1 StratLab purple palette.</p>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v2.0.0</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-07-21</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">Modern frontend: the post-race UI moves to a React web app</p>
    <p class="rl-summary">The Streamlit post-race interface is fully replaced by a React web app (React 19, Vite, TypeScript, Tailwind, ECharts, TanStack Router/Query, Zustand) across six surfaces: dashboard, comparison (60fps replay), model lab, strategy, race analysis, and a streaming chat that renders each tool result inline. The FastAPI backend, the six agents, the orchestrator and the models are unchanged: a presentation-layer swap, not a rebuild.</p>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v2.1.0 to v2.5.1</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-07-28</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">Decision memory, and a round of correctness hardening</p>
    <p class="rl-summary">The orchestrator gained a per-race <strong>decision memory</strong>: a caller-owned accumulator rendered into the Layer 3 prompt, wired through the CLI, the arcade and the backend, so a recommendation can say what changed since the last lap and why. Alongside it, a run of correctness work on the Monte Carlo and the agents, including banding <code>threat_level</code> on the served calibrated scale rather than on raw-scale operating points, pricing the lap-number neutralisation union in all three places it lives, and breaking an exact scenario tie by a stated rule instead of by dictionary insertion order. Full detail in the <a href="https://github.com/VforVitorio/F1-StratLab/blob/main/CHANGELOG.md" target="_blank" rel="noopener noreferrer">changelog</a>.</p>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v2.6.0</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-09-03</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">PITWALL, a designed Arcade, and a startup that stops making you wait</p>
    <p class="rl-summary">The trackside surface is now <strong>PITWALL</strong>: two desktop windows built in React and hosted in a platform webview, a DATA window with the timing tower, the bests panel, the race-pace grid, the track ring and the radio feed, and an AGENTS window that shows the decision and the six consoles behind it. They run alongside the pyglet replay rather than replacing it, and the <code>lap_state</code> contract and the agents are unchanged. The replay itself got a design pass over the launch menu and the circuit layout, and every one of the 70 rounds of 2023 to 2025 now loads from the menu where only one did.</p>
    <p class="rl-summary">The AGENTS window also gained a <strong>PIT EXIT</strong> card, which answers the one question a pit wall asks before every stop: if we box on this lap, what position do we rejoin in, and which cars land either side. It reads <code>P1 &rarr; P3</code> under an <em>if we box now</em> header, with the car ahead and the car behind named and the gap to each. The number is the one the projection layer is graded on, <strong>86.1% within one position over 552 real green-flag stops of 2025</strong>, because it is computed at the same two-lap horizon the ground truth measures rather than at the five-lap one the strategy scoring uses. RADIO gave up one of its two columns to make room, so the bottom row now runs three columns wide.</p>
    <p class="rl-summary">Startup and per-lap cost came down with it. <code>f1-sim --help</code> went from 12.6 s to 3.6 s and a five-lap offline run from 15.6 s to 5.5 s, because importing an agent no longer drags the LLM stack in behind it; N25's confidence interval went from 660 ms to 5.9 ms a lap by scoring one perturbed block instead of two hundred single rows, returning the same numbers; loading an already-cached race got faster with the garbage collector held off during the read, and the pit-wall windows no longer pay 300 ms for the race on the first request they block on. Full detail in the <a href="https://github.com/VforVitorio/F1-StratLab/blob/main/CHANGELOG.md" target="_blank" rel="noopener noreferrer">changelog</a>.</p>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v2.7.0</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-09-29</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">Provider handling, RAG refresh and replay fixes</p>
    <p class="rl-summary">No-LLM PLAN now distinguishes an absent future stop from an unknown plan. Requests that omit <code>provider</code> keep the configured default. Season-scoped, article-aware FIA retrieval covers the 2026 rules, and replay caches load faster with lower memory use. The deterministic scorer and both five-lap horizons are unchanged after the #715/#724 evidence review. The <a href="https://github.com/VforVitorio/F1-StratLab/releases/tag/v2.7.0" target="_blank" rel="noopener noreferrer">release notes</a> summarize the release.</p>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v2.7.7</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-12-01</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">CPU-only Linux installs</p>
    <p class="rl-summary">Linux source installs now use CPU Torch, Torchvision and <code>xgboost-cpu</code>. CI installs the Git source with <code>uv tool install</code>, runs the CLI entry points and exercises the CPU inference libraries. The <a href="https://github.com/VforVitorio/F1-StratLab/releases/tag/v2.7.7" target="_blank" rel="noopener noreferrer">release notes</a> summarize the release.</p>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v2.7.11</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-12-11</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">Security fixes and dependency updates</p>
    <p class="rl-summary">The root dependency lock no longer includes vulnerable <code>orjson</code>. Compose services bind to loopback by default. The <a href="https://github.com/VforVitorio/F1-StratLab/releases/tag/v2.7.11" target="_blank" rel="noopener noreferrer">release notes</a> list the fixes.</p>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v2.7.15</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-12-24</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">Local ChatGPT plan access</p>
    <p class="rl-summary">The CLI, Arcade and native Telemetry Chat share connected account and model settings. The <a href="https://github.com/VforVitorio/F1-StratLab/releases/tag/v2.7.15" target="_blank" rel="noopener noreferrer">release notes</a> cover plan limits and inference profiles.</p>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v2.7.16</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-12-26</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">ChatGPT plan packaging fix</p>
    <p class="rl-summary">Corrected package version metadata and test collection for ChatGPT plan support. See the <a href="https://github.com/VforVitorio/F1-StratLab/releases/tag/v2.7.16" target="_blank" rel="noopener noreferrer">release notes</a>.</p>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v2.7.17</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-12-27</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">Faster Arcade replay preparation</p>
    <p class="rl-summary">Arcade computes lap boundaries once per driver and checks whether older cached tyre windows agree with local timing. See the <a href="https://github.com/VforVitorio/F1-StratLab/releases/tag/v2.7.17" target="_blank" rel="noopener noreferrer">release notes</a> for measured results.</p>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v2.7.18</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2026-12-30</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">Telemetry Help and optional Arcade 3D</p>
    <p class="rl-summary">Home saves the session selection and Help opens six Bahrain 2025 examples. Arcade can open a Windows 3D view with an SL26 livery. Replay fixes align decisions with the information available at the cutoff. See the <a href="https://github.com/VforVitorio/F1-StratLab/releases/tag/v2.7.18" target="_blank" rel="noopener noreferrer">release notes</a>.</p>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot done"></div>
  <div class="rl-card">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v2.7.19</span>
      <span class="rl-date"><span class="sr-only">Date: </span>2027-01-02</span>
      <span class="rl-badge done-badge"><span class="sr-only">Status: </span>Shipped</span>
    </div>
    <p class="rl-title">Strategy regression checks and documentation links</p>
    <p class="rl-summary">CI runs 18 Monte Carlo regression cases without local model weights. Documentation links open the requested section. See the <a href="https://github.com/VforVitorio/F1-StratLab/releases/tag/v2.7.19" target="_blank" rel="noopener noreferrer">release notes</a>.</p>
  </div>
</li>

</ul>

<p class="rl-section-label">Planned milestones</p>

<p><strong>Pre-TFM gate:</strong> Do not start Rival Agent implementation until core bug, security, correctness, performance-regression, and audit issues are resolved on <code>main</code> with required checks green, or retired with an evidence-backed <code>not planned</code> decision. Unscheduled features remain roadmap proposals.</p>

<ul class="rl-wrap">

<li class="rl-item">
  <div class="rl-dot planned"></div>
  <div class="rl-card planned">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v2.8.0</span>
      <span class="rl-badge planned-badge"><span class="sr-only">Status: </span>Planned</span>
    </div>
    <p class="rl-title">Rival Agent response forecasts</p>
    <p class="rl-summary">A new, additive LangGraph node that estimates how nearby rivals may respond to each candidate action (pit window, compound, undercut / overcut) and feeds it to the orchestrator. Recommendations move from reactive to anticipatory. The six existing agents are untouched. Validated by ablation against real 2024-2025 pit-stop outcomes.</p>
  </div>
</li>

<li class="rl-item">
  <div class="rl-dot planned"></div>
  <div class="rl-card planned">
    <div class="rl-header">
      <span class="rl-version"><span class="sr-only">Version: </span>v3.0.0</span>
      <span class="rl-badge planned-badge"><span class="sr-only">Status: </span>Planned</span>
    </div>
    <p class="rl-title">Live race inference</p>
    <p class="rl-summary">Real-time OpenF1 WebSocket ingestion. The <code>lap_state</code> contract is unchanged, so agents and the orchestrator do not change.</p>
  </div>
</li>

</ul>

---

## Post-TFG project proposals

The post-TFG plan proposes four projects outside the core release train. Their repository boundaries and release cadence are not committed.

<div class="rl-side-grid">

<div class="rl-side-card">
  <p class="rl-repo">gridmind</p>
  <p class="rl-repo-desc">Proposed Unsloth LoRA fine-tune of a Gemma-family LLM on an F1 text corpus for F1-specific strategy reasoning.</p>
</div>

<div class="rl-side-card">
  <p class="rl-repo">radiogate</p>
  <p class="rl-repo-desc">Proposed large-scale F1 team-radio NLP corpus with auto-labelling and a deception and bluffing signal detector.</p>
</div>

<div class="rl-side-card">
  <p class="rl-repo">pitlab</p>
  <p class="rl-repo-desc">Proposed MLOps studio for downloading, merging, inspecting and retraining data, with clustering-aware per-GP workflows.</p>
</div>

<div class="rl-side-card">
  <p class="rl-repo">box-bot</p>
  <p class="rl-repo-desc">Proposed automated X account that narrates the orchestrator during a Grand Prix.</p>
</div>

</div>

## Maintenance before Rival Agent

The radio alert audit ([#306](https://github.com/VforVitorio/F1-StratLab/issues/306)) is complete. Telemetry now offers [session setup and a six-step tutorial](https://github.com/VforVitorio/F1_Telemetry_Manager/issues/41). [Visual regression checks (#1407)](https://github.com/VforVitorio/F1-StratLab/issues/1407) now cover 37 React states in Chromium. The [webapp job](https://github.com/VforVitorio/F1_Telemetry_Manager/actions/runs/52802191384) compares the app with reviewed React screenshots.

1. **Strategy stability ([#208](https://github.com/VforVitorio/F1-StratLab/issues/208)).** Measure how seeds, sample counts, routing and pit signals affect decisions. Keep the production default of 500 simulations.
2. **Incomplete race data ([#209](https://github.com/VforVitorio/F1-StratLab/issues/209)).** Check recommendations against the information available on each lap. Close the tracking epic ([#205](https://github.com/VforVitorio/F1-StratLab/issues/205)) once both audits are on main and any outstanding findings have their own records.
3. **Security review.** Recheck open advisories before starting the TFM. Evaluate PyArrow and NumPy 2 together in isolation. Verify clean installs, Parquet reads, model outputs and race replays in both repositories. Recheck Bleach and verify the full scan on main.

**After the TFM.** Revisit [pit timing research (#724)](https://github.com/VforVitorio/F1-StratLab/issues/724) when evidence available before pit entry can establish that a team could choose when to stop. Of 573 events, four had forced windows and 569 lacked a confirmed choice. The [evidence review](https://github.com/VforVitorio/F1-StratLab/blob/main/documents/audits/DESIGN_724_final_decision.md) keeps the current scorer and both five-lap windows unchanged. Validate future tyre costs and legal alternatives before proposing any change.

Rebuild the [#715 cohort](https://github.com/VforVitorio/F1-StratLab/issues/715) using only pre-entry evidence. Report unknown and masked windows separately from missed calls, including the 81 unresolved cases in the 150-event review. Repeat the comparison if eligibility or the horizon changes. The 12.85 s mean absolute error measures uncertainty in the tyre cost estimate. It cannot tell us how much time a driver lost.

Freeze each action before sampling outcomes. Compare legal continuations with zero, one or several required stops across both scoring paths. Preserve the 500 draws and their order, the cliff cost cap and pending rival stops. Evaluate deterministic and rich recommendations separately. Changing production scoring requires evidence on both discretionary stops and continuation costs, followed by separate approval.

The [cost and latency review (#261)](https://github.com/VforVitorio/F1-StratLab/issues/261) delivered provider safeguards (#263), model selection (#264) and streaming feedback (#266). The following measurements can wait until after the TFM.

1. [Measure usage (#262)](https://github.com/VforVitorio/F1-StratLab/issues/262). Start with `token_meter.py` and `scripts/llm_cost_probe.py`. Count each specialist, orchestrator, chat, summary and retry attempt once, including streamed calls. Reconcile recorded responses offline, including cache hits and missing usage. Report latency, input, output and cached tokens per race and chat by provider and model. Separate startup from steady state and distinguish local runs, plan usage and API charges. Cite dated prices and currency or mark costs unknown. Paid measurements require separate approval.
2. [Reduce repeat work (#265)](https://github.com/VforVitorio/F1-StratLab/issues/265). Reuse summaries only for identical history in the same conversation. Test edits, resets, concurrent chats and failed summaries. Keep untrusted text out of system instructions. Check provider cache rules before moving stable prefixes first or compacting radio JSON. Preserve evidence and event order. Compare calls, cache hits, latency and cost on identical inputs. Require #209 before adopting N31 changes. Keep the existing path if quality drops or savings are negligible.

The v2.8 Rival Agent will live in a separate Git submodule and use 2025 races. Freeze the 24-race benchmark ([#210](https://github.com/VforVitorio/F1-StratLab/issues/210)), build reproducible response data ([#247](https://github.com/VforVitorio/F1-StratLab/issues/247)) and define what a pit wall can observe ([#282](https://github.com/VforVitorio/F1-StratLab/issues/282)). Compare how rivals might respond if our driver stops now or stays out. Display forecasts in PITWALL only after validation ([#286](https://github.com/VforVitorio/F1-StratLab/issues/286)).

### Model adaptation and live gaps

For [#193](https://github.com/VforVitorio/F1-StratLab/issues/193), compare a real 2026 race with a 2025 control on supported telemetry, replay and evaluation paths without paid inference. Record the commit, FIA revisions, driver, source, model versions and inputs. Check team, circuit and compound identifiers, clusters, stint limits, N12 features, DRS and overtaking modes. Trace radio and regulation terms where used. Check warnings, explicit refusals, silent defaults and future data leakage. Report missing data separately. Replay success alone cannot establish prediction quality.

Keep the specialist and orchestrator roles, 500 draws and one decision per eligible lap. Require regression tests and green CI on main for confirmed defects, and record evidence for exclusions. Track live ingestion and RadioGate vocabulary separately.

Plan [2026 compatibility](https://github.com/VforVitorio/F1-StratLab/issues/193) well after the Rival Agent TFM. Consider a dedicated release for data compatibility, model retraining, validation and rollback. The version and date remain open. The public strategy CLI stays on 2025. Retain the following proposals from [#189](https://github.com/VforVitorio/F1-StratLab/issues/189).

- [#190](https://github.com/VforVitorio/F1-StratLab/issues/190). Extract N01 to N16 training and transforms into `src/strategy/training/` without editing notebooks, agent internals or the protected CLI. Use relative paths in an era-versioned `model_registry.json`. Reproduce all seven artifacts from Hugging Face through `f1-train` and document any differences.
- [#192](https://github.com/VforVitorio/F1-StratLab/issues/192). Ingest supported practice, qualifying, sprint qualifying, sprint, race and preseason sessions through the shared data cache and an era-aware Hugging Face layout. Record valid labels by session, validate the practice fuel estimator for tyre degradation and reconcile a full 2025 weekend against FastF1 within 5% per session or explain differences.
- [#194](https://github.com/VforVitorio/F1-StratLab/issues/194). After the relevant prerequisites, compare RevIN, year embeddings, ShifTS and TAFAS with temporal ablations. Define cold starts, cluster pooling, mid-season refresh, calibration, acceptance and rollback against the previous model and accumulating 2026 holdouts. Keep PitLab separate.

[PITWALL live gaps (#931)](https://github.com/VforVitorio/F1-StratLab/issues/931) was closed as not planned. PITWALL keeps the lap-based display. Reconsider sub-lap GAP and INT after the observation contract in #282 and a measured UTC anchor that matches a known crossing. Compare OpenF1 intervals with replay timing, label their source, and check stale samples and missing drivers. Melbourne 2025 covered 19 drivers at a median interval of 4.27 seconds.

## Deferred core proposals

These proposals are retained for later planning and are not active maintenance work.

- PitLab covers ingestion, preparation, stable source identity, and preview-join manifests for stages 1–2. The v3.0 proposals above preserve the retraining and registry requirements from #189. The separate Hugging Face migration moves `VforVitorio/f1-strategy-dataset`, splits model weights, updates the loader, and documents redirects. Preserve the revision pins delivered in #294 ([#248](https://github.com/VforVitorio/F1-StratLab/issues/248), [#246](https://github.com/VforVitorio/F1-StratLab/issues/246)).
- Long-horizon work proceeds from separate safety-car and virtual-safety-car calibration on 71 races, to pre-race contingency lookup and validation on 1,810 stops, then to target-car traffic and rejoin-cost research. Keep traffic valuation distinct from the five-lap stop decision and leave the MONITOR layer out of scope ([#648](https://github.com/VforVitorio/F1-StratLab/issues/648), [#649](https://github.com/VforVitorio/F1-StratLab/issues/649), [#650](https://github.com/VforVitorio/F1-StratLab/issues/650), [#651](https://github.com/VforVitorio/F1-StratLab/issues/651)).
- CLI distribution work covers the `src/f1_strat_manager/cli/` package, a distribution smoke test, and an entry-point change only after output parity and explicit approval. Desktop packaging needs a real clean-install spike with Tauri, FastAPI, React, ML dependencies, Whisper, and Qdrant. PyPI publishing requires a verified release wheel, trusted publishing, and provenance ([#238](https://github.com/VforVitorio/F1-StratLab/issues/238), [#295](https://github.com/VforVitorio/F1-StratLab/issues/295), [#297](https://github.com/VforVitorio/F1-StratLab/issues/297)).
- Decide PITWALL/web parity only after the web pit wall and agent cards can be compared with the native circuit using replay and seek measurements. Give radio rows stable keys that survive insertions and preserve duplicate events before adding row motion. Keep model refresh criteria at span-F1 0.70 on the reserved GOLD set, against the 0.4151 baseline and four weak classes; core 2026 checks remain in #193 and RadioGate vocabulary work is separate ([#287](https://github.com/VforVitorio/F1-StratLab/issues/287), [#1075](https://github.com/VforVitorio/F1-StratLab/issues/1075), [#307](https://github.com/VforVitorio/F1-StratLab/issues/307)).
- The no-LLM wake gate and manual override shipped in #1242 and #1267. Rich-mode wake gating remains deferred until a one-race parity and cost measurement is approved; the proposed run needs about 25 paid LLM calls ([#1201](https://github.com/VforVitorio/F1-StratLab/issues/1201)).
