# Roadmap

**F1 Digital Twin Multi-Agent System - Final Degree Project**

Timeline: legacy closure May 2025; TFG active development Feb 2026 - Apr 2026; thesis delivery May - Jun 2026.

---

## Overview

F1 StratLab replays historical Formula 1 telemetry and produces per-lap strategy recommendations. Six specialist agents provide evidence to a Python orchestrator, which routes conditional work and scores eligible actions with a shared 500-draw Monte Carlo simulation. The system uses FastF1 and OpenF1 data, FIA regulation retrieval, a CLI, Arcade with PITWALL, and a React web application backed by FastAPI. Live Kafka and WebSocket ingestion remains deferred.

**Key Technologies:** FastAPI, React, Vite, TypeScript, FastMCP, XGBoost, LightGBM, PyTorch, LangChain, LangGraph adapters, Qdrant, BGE-M3, Arcade

---

## Release Strategy

Development follows an incremental approach. v0.1-v0.5 covered project setup and integration; v0.6 closed out the data engineering phase; v0.7-v0.8.2 built the ML and NLP foundations; v0.9-v0.11 delivered the multi-agent system, RAG, and CLI distribution.

**Three-release distribution model (v0.12+):** The project ships as three independent artifacts because each has different distribution mechanics:
- **R1: CLI wheel** (`f1-strat`, `f1-sim`): pip-installable wheel on GitHub Releases, lazy HF data download
- **R2: Arcade**: `uv tool install` console script (`f1-arcade`) for interactive race replay visualization, container deploy was evaluated and descoped (pyglet + Qt need a host OpenGL context and native display; see `INSTALL.md`)
- **R3: Web app**: Docker Compose runs the React SPA and FastAPI backend in two services; Qdrant runs on disk inside the backend.

---

## v0.1-v0.5 - Legacy Integration & Setup

- [X] **Status:** Completed (legacy phase, superseded by TFG development from v0.6 onwards)
- [X] **Release Dates:** v0.1: May 9, 2025; v0.5: May 23, 2025

Legacy iteration of the project, delivered as the final assignment for the third-year courses (Speech & NLP, Advanced ML, Computer Vision, Intelligent Systems). Integrated F1_Telemetry_Manager submodule and established modular project structure. Set up Docker Compose orchestration and configured base YAML configs for models and logging. A `legacy_version` branch (merged 2025-09-07) preserves this phase; TFG development proper starts at v0.6.

**Note:** Kafka + WebSocket streaming was descoped entirely during v0.12 (April 2026). At the time, REST endpoints over parquet replay served the Streamlit and Arcade surfaces.

**Deliverables:**

- [X] Modular repository structure with src/, notebooks/, data/, legacy/
- [X] Submodule integration preserving existing telemetry backend
- [X] Python package setup with editable install
- [X] Data organization by year/race hierarchy
- [X] Base Docker Compose configuration
- [X] FastAPI backend verification (7 endpoint categories operational)

**Success Criteria:**

- [X] Clean imports from src modules
- [X] Docker Compose successfully launches base services
- [X] Project installable via pip install -e .
- [X] REST API endpoints verified and documented

---

## v0.6.0 - Data Engineering Pipeline

- [X] **Status:** Completed (first TFG release, formal start of active development)
- [X] **Release Date:** February 12, 2026

Closed out the full data engineering phase. From raw FastF1 telemetry to a clean, feature-rich dataset ready to feed into the ML models. Previous notebooks moved to `legacy/`; new structure built around TFG architecture.

**Goals:**

- [X] Download and organize 2023-2025 seasons data (N01, extended to 2025, Miami/Barcelona alias fixes)
- [X] Master EDA: data exploration, cleaning, validation
- [X] Circuit clustering using K-Means k=4, fitted on 2023-2024, serialized with joblib; 2025 inference via `kmeans.predict()` without refit (N03)
- [X] Feature engineering: 48-column dataset, ~45k clean racing laps; fuel-corrected degradation, sequential lap features, rolling 3-lap degradation, race context, circuit cluster merge (N04)
- [X] 2025 saved as held-out test set; it never touches training data

**Deliverables:**

- [X] Clean datasets in data/processed/ (2023, 2024, 2025 separate)
- [X] Circuit clusters defined and validated (`circuit_clusters_k4.parquet`, 25 circuits, 0 unknowns on 2023-2025)
- [X] notebooks/data_engineering/ with all EDA and pipeline notebooks
- [X] Dataset published to HuggingFace Hub (`VforVitorio/f1-strategy-dataset`)

**Success Metrics:**

- [X] All GPs downloaded and validated (2023-2025)
- [X] 4 circuit clusters identified with clear characteristics
- [X] Data quality checks pass (no missing critical fields)
- [X] Feature engineering pipeline reproducible

---

## v0.7.0 - ML Foundation: Lap Time & Tire Degradation

- [X] **Status:** Completed
- [X] **Release Date:** March 5, 2026
- [X] **Critical Milestone**

Developed and trained the first two ML models: lap time prediction (XGBoost) and tire degradation (TCN + MC Dropout). All experimentation in notebooks, models exported to `data/models/`.

**Lap Time Predictor (N06):**

- [X] EDA and data exploration
- [X] XGBoost delta-lap-time model with circuit clustering features
- [X] Hyperparameter tuning via GridSearch / cross-validation
- [X] Model exported to `data/models/lap_time/`
- [X] Target: MAE <0.5s. **Achieved: MAE 0.4104s on 2025 test data** ✅

**Tire Degradation Predictor (N07-N10):**

- [X] EDA and degradation analysis (N07, N08)
- [X] TCN (Temporal Convolutional Network) architecture in PyTorch (N09)
- [X] Per-compound fine-tuning (SOFT / MEDIUM / HARD)
- [X] MC Dropout for uncertainty quantification (N=50 forward passes)
- [X] Calibration JSON exported alongside model weights
- [X] Model exported to `data/models/tire_degradation/`
- [X] Target R² >0.85: **missed**. Final tire-deg MAE 0.7078s on 2025 holdout (best compound C2 0.5501s)

**Important Note - Tire Compound Mapping:**
The runtime reads per-year, per-GP assignments from `data/tire_compounds_by_race.json` and maps SOFT/MEDIUM/HARD to the Pirelli C1-C6 IDs before selecting the tire model. If the file or a GP assignment is missing, inference uses its C3/C2/C1 fallback. The mapping is data-backed, not a future manual enhancement.

**Success Metrics:**

- [X] Lap Time: MAE 0.4104s on 2025 (target <0.5s ✅ / stretch <0.3s ⬜)
- [X] Tire Degradation model operational with MC Dropout uncertainty
- [X] All experiments documented in notebooks/strategy/

---

## v0.8.0 - Additional Predictors (merged into v0.8.1)

- [X] **Status:** Completed (never tagged as a standalone release; notebooks N11-N14 shipped together with N15-N16 under the v0.8.1 tag on 2026-03-13)
- [X] **Reference:** content is the N11-N14 subset described below and the v0.8.1 section that follows

Expand ML capabilities with additional prediction models for overtake probability and safety car deployment. Sector time predictor descoped (no meaningful contribution over N06 delta model for the Strategy Agent).

**Sector Time Predictor:**

- [ ] ~~Descoped~~ (does not add value over lap delta model for Strategy Agent use case)

**Overtake Probability (N11 + N12):**

- [X] EDA and overtake pattern analysis: `N11_overtake_eda.ipynb`
- [X] 28,494 labeled pairs (2023-2025), gap ≤ 2.5s, 8.44% positive rate
- [X] LightGBM binary classifier, Optuna hyperparameter search
- [X] Platt calibration on 2024 validation set
- [X] Window simulation: P(overtake in N laps) = 1 − ∏(1 − Pₖ)
- [X] Model exported to `data/models/overtake_probability/`
- [X] Labeled dataset published to HuggingFace Hub
- [X] **Achieved: AUC-PR 0.5491, AUC-ROC 0.8758, threshold 0.80** ✅

**Safety Car Probability (N13 + N14):**

- [X] Dataset construction: `N13_sc_eda.ipynb`
  - 58 races loaded, 3,275 labeled race-lap rows; SC+VSC: 6.6% of all laps
  - Sources: `session.laps` + `session.track_status` + `session.race_control_messages`
  - Three SC targets built: `sc_within_3_laps` (3.5%), `sc_within_5_laps` (5.6%), `sc_within_7_laps` (7.5%)
  - `circuit_sc_rate` added as historical prior per circuit
  - Dataset exported: `data/processed/sc_labeled/sc_labeled_2023_2025.parquet` (43 cols, 3,275 rows)
- [X] LightGBM binary classifier + Optuna + Platt calibration: `N14_sc_model.ipynb`
  - **Achieved: AUC-PR 0.0723 (baseline 0.0432, lift 1.67×), AUC-ROC 0.6411** ✅
  - Target selected: `sc_within_3_laps` (best lift vs 5-lap 1.44×, 7-lap 1.29×)
  - Threshold (F2): 0.234 | F2=0.2537 | Precision=0.08 | Recall=0.56
  - SHAP top: lap_time_std_z > tyre_life_max > track_temp > circuit_sc_rate > air_temp
  - Framing: **soft contextual prior** for Strategy Agent, not deterministic SC predictor
- [X] Model exported to `data/models/safety_car_probability/`
  - `lgbm_sc_v1.pkl` + `calibrator_sc_v1.pkl` + `feature_list_v1.json`

**Success Metrics:**

- [X] Overtake: AUC-PR 0.5491, AUC-ROC 0.8758 (train 2023+2024 / test 2025) ✅
- [X] Safety Car: AUC-PR 0.0723, lift 1.67× over baseline, AUC-ROC 0.6411 ✅ (reframed as soft prior)
- [X] Per-cluster performance validated on 2025 test data (overtake) ✅

---

## v0.8.1 - Extended ML Models

- [X] **Status:** Completed
- [X] **Release Date:** March 13, 2026

Additional predictive models extending the ML foundation: pit stop duration quantile regression and undercut success classification. Causal TCN alternative archived as negative result.

**Battle Outcome Temporal: Causal TCN (N12B), Negative Result:**

- [X] Causal TCN implemented and trained: `notebooks/strategy/overtake_probability/N12B_overtake_tcn.ipynb`
- [X] **Result: negative.** AUC-PR ~0.10 vs N12 LightGBM 0.5491
- [X] Root cause: N12 already encodes temporal signal via `pace_delta_rolling3` / `gap_trend`; TCN cannot rediscover what is already explicit on ~18k sequences
- [X] **N12 LightGBM remains production model.** N12B archived as documented negative result. Valid finding: explicit feature engineering dominates raw sequence modeling on small datasets.

**Pit Stop Duration: Quantile Regression (N15):**

- [X] EDA integrated in same notebook
- [X] **Model:** `sklearn.HistGradientBoostingRegressor(loss='quantile')` × 3 fits (P05/P50/P95)
- [X] Target: `physical_stop_est` [2.0-4.5s], physical stop only, pit lane traversal subtracted per circuit
- [X] Features: team, year, tyre_life_in, lap_number, compound_id, compound_change, under_sc, tight_pit_box, team_year_median
- [X] Notebook: `notebooks/strategy/pit_prediction/N15_pit_duration.ipynb`
- [X] Export: `data/models/pit_prediction/hist_pit_p05/p50/p95_v1.pkl` + `model_config.json`
- [X] **Achieved: P50 MAE 0.487s vs baseline 0.555s** ✅

**Undercut Success Predictor (N16):**

- [X] Label: driver X pits before rival Y (≤5 laps) → X gains position after pit sequence = success
- [X] Dataset: 1,032 labeled pairs (2023-2025), DRY_COMPOUNDS only (SOFT/MEDIUM/HARD)
- [X] **Model:** LightGBM binary (same architecture as N12/N14) + Platt calibration
- [X] Features (13): pos_gap_at_pit, pace_delta, tyre_life_diff, circuit_undercut_rate, lap_race_pct, compound_x/y_id, compound_delta, pit_duration_delta, circuit_undercut_rate (target enc), team_x_undercut_rate (target enc)
- [X] SHAP top: pos_gap_at_pit > pace_delta > circuit_undercut_rate > tyre_life_diff
- [X] Notebook: `notebooks/strategy/pit_prediction/N16_undercut.ipynb`
- [X] Export: `data/models/pit_prediction/lgbm_undercut_v1.pkl` + `calibrator_undercut_v1.pkl` + `model_config_undercut_v1.json`
- [X] **Achieved: AUC-PR 0.6739, AUC-ROC 0.7708, threshold 0.522** ✅

**Success Metrics:**

- [X] N12B Causal TCN: archived. AUC-PR ~0.10, N12 production model unchanged ✅
- [X] N15 Pit Duration: P50 MAE 0.487s (target <0.5s ✅)
- [X] N16 Undercut: AUC-ROC 0.7708 (target >0.75 ✅)

---

## v0.8.2 - NLP Radio Processing Pipeline

- [X] **Status:** Completed
- [X] **Release Date:** March 22, 2026

NLP pipeline for the Radio Agent: converts raw team radio audio into structured signals (sentiment, intent, F1 entities) consumed by the Strategy Agent. Legacy notebooks `legacy/notebooks/NLP_radio_processing/N00-N06` migrated and updated to `notebooks/nlp/N17-N23`, plus a new N24 notebook for Race Control Messages.

**Pipeline architecture:**

```
Audio (MP3/WAV) → N18 Whisper ASR → text
                                      ├─► N20 BERT Sentiment
                                      ├─► N21 Intent Classifier
                                      └─► N22 Custom NER (F1 entities)
                                                    └─► N23 Merging → JSON output

N24 Race Control Messages → structured SC/VSC/flags/penalties
```

**N17: Data Labeling & Dataset Radio:**

- [X] Label transcriptions with intent + sentiment + entities
- [X] Source: `VforVitorio/f1-strategy-dataset` (HuggingFace)
- [X] Notebook: `notebooks/nlp/N17_radio_labeling.ipynb`

**N18: Radio Transcription (Whisper ASR):**

- [X] Whisper ASR for F1 radio transcription
- [X] Notebook: `notebooks/nlp/N18_radio_transcription.ipynb`

**N19: Sentiment Baseline (VADER):**

- [X] Rule-based VADER baseline benchmark
- [X] Notebook: `notebooks/nlp/N19_sentiment_vader.ipynb`

**N20: RoBERTa Sentiment Fine-tuning:**

- [X] Fine-tuned `roberta-base`: 3-class sentiment on labeled radio messages
- [X] **Achieved: 0.84 test accuracy (macro-F1 0.75)** ✅
- [X] Export: model state dict to `data/models/nlp/`
- [X] Notebook: `notebooks/nlp/N20_bert_sentiment.ipynb`

**N21: Intent Classification:**

- [X] 5 intent classes via SetFit + ModernBERT; back-translation augmentation; DeBERTa-v3-large negative result documented
- [X] Notebook: `notebooks/nlp/N21_radio_intent.ipynb`

**N22: Custom NER (F1 Entities):**

- [X] BERT-large CoNLL-03 BIO token classifier; GLiNER zero-shot negative result documented
- [X] **Achieved: F1 = 0.42** (short radio transcriptions, limited training data)
- [X] Notebook: `notebooks/nlp/N22_ner_models.ipynb`

**N23: RCM Parser (Rule-based):**

- [X] Deterministic structured event extractor for `session.race_control_messages`; no ML required
- [X] Notebook: `notebooks/nlp/N23_rcm_parser.ipynb`

**N24: Unified NLP Pipeline:**

- [X] `run_pipeline(text)` → sentiment + intent + NER | `run_rcm_pipeline(rcm_row)` → structured event
- [X] **Achieved: GPU P95 latency 59.4 ms** ✅ (target <500 ms)
- [X] Export: `data/models/nlp/pipeline_config_v1.json`
- [X] Notebook: `notebooks/nlp/N24_nlp_pipeline.ipynb`

**Success Metrics:**

- [X] N20 RoBERTa Sentiment: 0.84 test accuracy (macro-F1 0.75) ✅
- [X] N21 Intent: SetFit 5-class classifier operational ✅
- [X] N22 NER: F1 = 0.42 (short-text constraint documented) ✅
- [X] N24 Pipeline: GPU P95 latency 59.4 ms (target <500 ms ✅)

---

## v0.9.0 - src/ Extraction & CLI Distribution

- [X] **Status:** Completed
- [X] **Release Date:** March 17, 2026

Extracted N25-N31 agent entry points to importable `src/agents/` modules. Built headless CLI simulation (`f1-sim`) with Rich Live rendering. Integrated OpenF1 team radio corpus with Whisper transcription pipeline. Published dataset and models to HuggingFace Hub.

**Agent extraction (all complete):**

1. [X] `src/agents/pace_agent.py`: `run_pace_agent()` → `PaceOutput`
2. [X] `src/agents/tire_agent.py`: `run_tire_agent()` → `TireOutput` (TireDegTCN bundles)
3. [X] `src/agents/race_situation_agent.py`: `run_race_situation_agent()` → `RaceSituationOutput`
4. [X] `src/agents/radio_agent.py`: `run_radio_agent()` → `RadioOutput` (3 NLP models)
5. [X] `src/agents/pit_strategy_agent.py`: `run_pit_strategy_agent()` → `PitStrategyOutput`
6. [X] `src/agents/rag_agent.py`: `run_rag_agent()` → `RegulationContext` (wraps src/rag/)
7. [X] `src/agents/strategy_orchestrator.py`: `run_strategy_orchestrator()` → `StrategyRecommendation`

**CLI simulation (`scripts/run_simulation_cli.py`):**

- [X] Rich Live lap-by-lap rendering with inference detail panel
- [X] Decision column: `ACTION·PACE·RISK` + Plan column (`→ L8 HARD vs NOR`)
- [X] No-LLM mode: ML models + MC simulation only, no API keys required
- [X] LLM mode: Full N31 orchestrator synthesis via OpenAI/LM Studio
- [X] Lap-1 hardening: `_get_lap_row` fallback, `_clamp_triangular`, incomplete-data guard
- [X] F1 strategic guard-rails: pit window (laps 5-last 3), minimum stint, compound-vs-distance, opening-lap threat discount, REACTIVE_SC only on confirmed SC

**Radio corpus pipeline (Track A):**

- [X] `src/f1_strat_manager/gp_slugs.py`: GP name → corpus slug resolution
- [X] `src/nlp/radio_runner.py`: `RadioPipelineRunner` + `WhisperTranscriber` + JSON cache
- [X] `src/f1_strat_manager/data_cache.py`: `ensure_radio_corpus()` lazy per-GP downloader
- [X] OpenF1 slug disambiguation for multi-race countries (Italy, United States)
- [X] Radio corpus published: 529 MP3s + 48 parquets on HuggingFace Hub

**CLI distribution:**

- [X] `pyproject.toml` with `[project.scripts]` entry points (`f1-strat`, `f1-sim`)
- [X] Lazy first-run data download from HuggingFace Hub (`ensure_setup()`)
- [X] Installable via `uv tool install git+https://github.com/VforVitorio/F1-StratLab.git`

**Success Metrics:**

- [X] All 7 `run_*` agent functions importable from `src/agents/`
- [X] CLI 4-gate test: Sakhir, Sakhir LLM, Spielberg VER, Imola. All pass
- [X] Linting passes (ruff)
- [X] Typecheck passes (mypy)

---

## v0.10.0 - Multi-Agent System

- [X] **Status:** Completed
- [X] **Release Date:** March 22, 2026

LangGraph multi-agent architecture replacing the legacy Experta rule engine. Seven specialised sub-agents (N25-N30) coordinate under a Supervisor Orchestrator (N31). Each agent wraps one or more ML models as `@tool`-decorated LangChain tools and returns a typed dataclass output including a `reasoning` field forwarded to N31.

N31 architecture has three layers: (1) dynamic MoE-style routing, which only activates the sub-agents relevant to the current race state; (2) Monte Carlo simulation, which samples from the probabilistic outputs of N25-N28 (bootstrap CI, MC Dropout P10/P50/P90, Platt-calibrated probabilities, quantile regression intervals) to rank strategy candidates by risk-adjusted expected outcome; (3) LLM synthesis, which aggregates all sub-agent reasoning texts plus MC scenario scores, with N30 regulation context acting as a hard constraint that eliminates illegal options before the LLM decides.

**Sub-agents:**

- [X] N25: Pace Agent, XGBoost N06 → `PaceOutput` (lap time + delta + bootstrap CI) ✅
- [X] N26: Tire Agent, TCN N09/N10 → `TireOutput` ✅
- [X] N27: Race Situation Agent, LightGBM N12/N14 → `RaceSituationOutput` ✅
- [X] N28: Pit Strategy Agent, N15/N16 + analytical undercut logic → `PitStrategyOutput` ✅
- [X] N29: Radio Agent, N24 NLP pipeline (N06-style synthesizer + Pydantic structured output) → `RadioOutput` ✅
- [X] N30: RAG Agent, Qdrant + BGE-M3 + LangGraph ReAct → `RegulationContext` ✅
- [X] N31: Strategy Orchestrator, LangGraph supervisor + Monte Carlo simulation layer + dynamic routing (MoE-style) ✅

**Success Metrics:**

- [X] All seven agents operational and coordinated ✅
- [X] End-to-end workflow from lap state to strategy recommendation ✅
- [X] Successful demo with historical race data (Bahrain 2025 multi-lap replay) ✅

---

## v0.11.0 - RAG System

- [X] **Status:** Completed
- [X] **Release Date:** March 30, 2026

Retrieval-augmented generation over FIA Sporting Regulations (2023-2025). Provides normative support for strategic decision-making. Implemented as N30 (notebook) + `src/rag/retriever.py` (importable module for N31).

**Implementation:**

- [X] `scripts/download_fia_pdfs.py`: scrapes FIA Sporting Reg PDFs into `data/rag/documents/`
- [X] `scripts/build_rag_index.py`: PDF → chunks → BGE-M3 embeddings → Qdrant local collection
- [X] `src/rag/retriever.py`: `RagRetriever` class + `query_rag_tool` LangChain tool
- [X] N30 notebook: LangGraph ReAct agent demo; `RegulationContext` structured output

**Technical Details:**

- [X] Embeddings: `BAAI/bge-m3` (1024-dim, RTX 5070)
- [X] Chunk size: 512 characters with 64-character overlap
- [X] Top-k: 5 chunks per query | 2,279 chunks indexed (3 PDFs)
- [X] Export: `data/models/agents/rag_agent_config_v1.json`

**Success Metrics:**

- [X] RAG retrieves relevant regulation passages (scores 0.62-0.76 on demo queries) ✅
- [X] `query_rag_tool` importable by N31 via `from src.rag.retriever import query_rag_tool` ✅
- [X] `RegulationContext.articles` provides reliable article citations from chunk metadata ✅

---

## v0.1.1 - R1 CLI Wheel Release

- [X] **Status:** Completed
- [X] **Release Date:** April 9, 2026

Intermediate tag that formalises the R1 distribution artifact built during v0.9. Ships the CLI wheel `f1_strat_manager-0.1.1-py3-none-any.whl` on GitHub Releases alongside the `uv tool install git+<repo>` install path. Scope strictly bundling/distribution; no functional or model changes relative to v0.11.0.

**Deliverables:**

- [X] `pyproject.toml` version bump to 0.1.1
- [X] Wheel built via `uv build` and attached to the v0.1.1 GitHub Release
- [X] `f1-strat` and `f1-sim` entry points verified post-install
- [X] README install section documents both `uv tool install git+` and offline wheel flows

---

## v0.12.0 - Interfaces & Distribution

- [X] **Status:** Completed
- [X] **Release Date:** April 15, 2026

Wire the multi-agent system into the FastAPI backend, expose strategy tools via FastMCP, build Streamlit dashboard pages, and integrate Arcade for race replay visualization. Three independent releases ship from this work (R1 CLI wheel, R2 Arcade, R3 Streamlit + Backend).

**Completed:**

- Phase 3.5 Proceso A ✅ 2026-04-15: `TelemetryStreamServer` (TCP :9998) + `StrategyState.snapshot_dict` + arcade broadcast wired in `F1ArcadeView.on_update`
- Phase 3.5 Proceso B ✅ 2026-04-18: PySide6 dashboard subprocess spawns both `MainWindow` (orchestrator + 6 sub-agent cards + reasoning tabs) and `TelemetryWindow` (2×2 circuit-comparison grid) from a single `f1-arcade --strategy` command; arcade-local `src/arcade/strategy_pipeline.py` duplicates the N31 orchestrator body so the arcade no longer depends on the FastAPI backend at runtime
- Phase 3.5 polish ✅ 2026-04-18 → 2026-04-20: Pirelli compound pills, alert flag chips, FiraCode mono stack, per-lap distance + FastF1 circuit length, F1-broadcast-style Delta chart, radio corpus injection via `RadioPipelineRunner`, all-20-cars toggle (A key), docs refresh with 5 drawio diagrams

**R1: CLI Release (wheel):** ✅ DONE

- [X] `pyproject.toml` entry points (`f1-strat`, `f1-sim`) ✅
- [X] Lazy first-run HF data download (`ensure_setup()`) ✅
- [X] Wheel build via `uv build` → `dist/f1_strat_manager-*.whl` ✅
- [X] Wheel `f1_strat_manager-0.1.1-py3-none-any.whl` attached to the v0.12.0 GitHub Release assets ✅
- [X] README install section documents both `uv tool install git+` and offline wheel flows ✅

**Step 9: FastAPI wiring (`src/telemetry/backend/`):** ✅ DONE

- [X] 9a: Router `api/v1/endpoints/strategy.py` exposes all agents + orchestrator ✅
  - POST /strategy/pace, /tire, /situation, /pit, /radio, /rag, /recommend. All live
- [X] 9b: `chat.py` upgraded; strategy-intent queries route to N31 orchestrator ✅
- [X] `sys.path` fix so telemetry backend imports cleanly from `src/agents/` ✅

**Step 10: FastMCP + Streamlit chat:** ✅ DONE

- [X] FastMCP server mounted alongside FastAPI; `/chat/` is an MCP client ✅
- [X] Phase 1: agent MCP tools: `predict_pace`, `predict_tire`, `predict_situation`, `predict_pit`, `analyze_radio`, `query_regulations`, `recommend_strategy` ✅
- [X] Phase 2: telemetry MCP tools via `FastMCP.from_openapi()`: `get_lap_times`, `get_telemetry`, `compare_drivers`, `get_race_data` (HTTP fallback for chat) ✅
- [X] **2026-04-14: inline Plotly chart rendering** for the 4 Phase 2 tools in the chat: new `chart_builders.py` (Streamlit-era, removed with that frontend in v2.0.0), `_render_chart` dispatcher, purple-outlined bubbles matching the agent cards. Backend trim split via `_trim_for_llm` so the UI receives the full payload. Qdrant singleton fix (`@lru_cache` on `get_retriever`) ✅
- [X] `pages/strategy.py`: Live strategy card (action badge, confidence bar, scenario scores, reasoning) ✅ (Streamlit-era; the React web app carries this surface since v2.0.0)
  - Sub-agent tabs: Pace (CI ribbon), Tyres (cliff gauge), Race Situation (overtake + SC gauges), Pit Analysis (undercut + duration)
- [X] `pages/race_analysis.py`: 5-tab race view (Overview, Competitive, Gap Analysis, Degradation, Predictions) ✅ (Streamlit-era; same migration as the row above)
  - Port legacy components from `legacy/app_streamlit_v1/` with N25-N31 API data sources

**Step 11: CLI simulation demo (`scripts/run_simulation_cli.py`):** ✅ DONE

- [X] Rich Live lap-by-lap rendering with inference detail panel (2,387 lines) ✅
- [X] Decision column `ACTION·PACE·RISK` + Plan column (`→ L8 HARD vs NOR`) ✅
- [X] Lap-1 path hardening, strategic guard-rails applied in N26/N27/N28/N31 prompts ✅
- [X] Kafka descoped and documented; historical-only data source acknowledged ✅

**Step 11.5: Simulation SSE backend (infra for Arcade):** ✅ DONE

- [X] `src/telemetry/backend/services/simulation/`: `simulate_race` generator + `guard_rails` module duplicated from CLI L1504-L1535 (CLI untouched) ✅
- [X] `POST /api/v1/strategy/simulate`: `StreamingResponse(media_type="text/event-stream")` emitting `start` → N×`lap` → `summary` events ✅
- [X] Validated via smoke unit (6-lap assertions) + FastAPI `TestClient` stream (5 frames, 200 OK, correct content-type) + CLI regression (no drift) ✅

**Step 12: Arcade simulation UI:** ✅ COMPLETE (Phase 3.5 Proceso B, 2026-04-18)

- [X] Three windows from one command: pyglet race replay, PySide6 strategy dashboard,
      PySide6 live telemetry (2x2 pyqtgraph grid). The Qt pair was retired and
      replaced by the two PITWALL windows. Single launcher:
      `python -m src.arcade.main --viewer --strategy ...`
- [X] Local strategy pipeline: `src/arcade/strategy_pipeline.py` duplicates the N31
      orchestrator body with verbose outputs. The arcade no longer calls the FastAPI
      SSE endpoint at runtime
- [X] `src/arcade/stream.py::TelemetryStreamServer` broadcasts merged arcade + strategy
      state over TCP 127.0.0.1:9998 at ~10 Hz; arcade spawns ONE dashboard subprocess
      that hosts both Qt windows in a shared `QApplication` event loop
- [X] Dashboard cards: orchestrator action + confidence + plan strip, 6 sub-agent cards
      (N25-N30) rendering raw per-model outputs, pace CI band, tire stint chart,
      reasoning tabs
- [X] `src/arcade/data.py::SessionData.location` from FastF1 `session.event['Location']`;
      `get_gp_names(year)` derives per-year calendars from
      `data/tire_compounds_by_race.json`; `pyqtgraph>=0.13.0` added to pyproject
- [X] `src/arcade/main.py` loads `.env` via `dotenv` so `OPENAI_API_KEY` reaches agents;
      default LLM provider flipped from `lmstudio` to `openai` (override with
      `F1_LLM_PROVIDER`)

**Step 13: Legacy cleanup:** ✅ Done (2026-07-26, #591)

- [X] Archive `src/agents/base_agent.py`, `src/agents/strategy_agent.py` and `src/agents/rules/`, all moved to `legacy/experta_engine/`
- [X] Retire the legacy jupytext `src/nlp/pipeline.py`, moved to `legacy/nlp_standalone/` with `ner.py`, `sentiment.py` and `radio_classifier.py`. There was nothing to replace: sentiment, intent and NER are loaded and run inside `src/agents/radio_agent.py`, and `src/nlp/` now holds only `radio_runner.py` and `rcm_state.py`, which the CLI, the arcade and the backend all import

**Driver + Team selection (single-driver perspective):**

At session start, the user selects `TEAM` and `DRIVER` (e.g. McLaren / NOR). This pair feeds `RaceStateManager`, which constructs every `RaceState` from that driver's perspective. All downstream agents operate within this boundary automatically.

**Arcade Visualization (R2):** ✅ shipped via `uv tool install` → `f1-arcade`

- [X] 2D circuit layout rendering with real-time car positions (all 20 cars, toggle `A` to hide 18 background dots)
- [X] DRS zone overlays + pit lane visualization (reference lap = quali fastest per f1_replay pattern)
- [X] Frame streaming from `RaceReplayEngine` at 10Hz (TCP broadcast on 127.0.0.1:9998)
- [X] Distribution: `uv tool install git+<repo>` exposes `f1-arcade` console script. Container deploy descoped. OpenGL + Qt through X forwarding is fragile cross-platform and offers no upside over the host install (`INSTALL.md` documents the rationale)

**Voice Mode: low-latency upgrade (optional):**

- [ ] **GPT-4o Realtime API** (preferred; integrates with existing OpenAI SDK, ~200-300ms)
- [ ] **Moshi** (Kyutai, open-source, local GPU, ~160ms full-duplex, offline fallback)
- [ ] Keep N24 NLP pipeline active for text-based analysis in parallel

**Streaming (Kafka + WebSocket): descoped, optional extension:**

- [ ] ~~Add WebSocket endpoints to FastAPI backend (hybrid REST + WebSocket)~~
- [ ] ~~MVP: /ws/replay endpoint for offline race replay @ 10Hz~~
- [ ] ~~Extension: /ws/live endpoint with Kafka consumer for real-time data~~

**Note:** Kafka + WebSocket streaming was descoped from the core TFG scope in April 2026. At the time, the application used historical parquet replay, and REST endpoints served the Streamlit and Arcade surfaces. Kafka would have added infrastructure complexity without a real-time data source. A live OpenF1 adapter remains a possible future architecture demo. See `documents/dev_docs/tasks/planning/PLANIFICACION_DETALLADA_TFG_v2.md` Phase 7.4 for the rationale.

**R3: Web app + backend release:**

- [X] Docker Compose: FastAPI backend + React web app (`docker-compose.yml`, two services). Qdrant runs on disk inside the backend; Kafka was descoped (see note above).
- [X] Streamlit Cloud + hosted FastAPI alternative retired with the Streamlit frontend in v2.0.0; it is not a supported deployment path.
- [X] Legacy cleanup: archive `base_agent.py`, `strategy_agent.py`, `rules/` and the standalone NLP modules. Done in step 13 above (#591)

**Success Metrics:**

- [ ] Strategy endpoints return valid agent outputs via REST
- [ ] FastMCP tools callable from `/chat/` with structured rendering
- Streamlit load-time target (<3 seconds): retired when the legacy frontend was removed in v2.0.0.
- [ ] Arcade maintains >30 FPS during race replay

---

## v0.13.0 - Testing & Validation (descoped as a standalone tag)

- [X] **Status:** Descoped. Testing and validation activities were folded into v1.0.0 (2026-04-20). No separate v0.13.0 tag exists.
- [X] **Reason:** the deliverables originally planned here were completed together with the final release, as the testing work sat on top of the v0.12.0 interfaces and could not be separated in time without delaying the thesis.

**Test scope actually executed (absorbed into v1.0.0):**

- [X] End-to-end CLI simulation with no-LLM and LLM modes on representative 2025 races
- [X] Smoke tests for agent imports and Arcade dashboard subprocess (`tests/agents/test_agents.py`, and a dashboard import test that was retired with the Qt windows PITWALL replaced)
- [X] FastAPI + FastMCP integration path validated via `TestClient` and manual chat interactions
- [X] Historical replay of the Bahrain 2025 GP used as the primary qualitative demo

**Current test workflows:** Push CI excludes `data`, `slow`, and `network` markers. The scheduled nightly workflow runs pytest without those exclusions, but data-dependent tests may skip when assets are absent. The 7-8 GB real CLI data-tier smoke is an on-demand workflow input.

**Work originally planned here that remains open for future iterations (outside the TFG scope):**

- [ ] Systematic per-cluster validation (Monaco, Monza, Spielberg, Singapore 2025) with documented tolerances
- [ ] Load and memory profiling targets (>100 req/s, p95 <50ms, <4 GB peak)

---

## v1.0.0 - Final Release

- [X] **Status:** Completed (software release; thesis delivery follows the UIE calendar)
- [X] **Release Date:** April 20, 2026

Code freeze of the TFG software. Consolidates the interfaces closed in v0.12.0 (Arcade MVP, Streamlit + FastAPI + FastMCP, CLI) and the multi-agent + RAG stack from v0.10-v0.11 into a single, tagged production release. Thesis document, defense materials and demonstration video are finalised separately and delivered in the May-June 2026 UIE submission window.

**Software deliverables:** ✅

- [X] R1: CLI wheel on GitHub Releases (`f1-strat`, `f1-sim`), tagged under v0.1.1 and bundled with v0.12.0 assets
- [X] R2: Arcade replay distributed via `uv tool install git+<repo>` → `f1-arcade` console script (OpenGL/Qt container path dropped)
- [X] R3: React web app + FastAPI backend operational through Docker Compose (two services)
- [X] Seven coordinated LangGraph agents (N25-N31) with RAG grounding and Monte Carlo ranking
- [X] End-to-end qualitative demo: Bahrain 2025 GP replay with 28 radio messages and 76 RCMs

**Documentation deliverables (tracked outside this tag):**

- [ ] Thesis document with methodology, results, and conclusions (submitted via UIE portal)
- [ ] Defense presentation (~20 slides)
- [ ] 5-minute demonstration video (CLI + Streamlit + Arcade)
- [ ] Technical documentation: API docs, deployment guide

**Success Criteria:**

- [X] All three software release artifacts installable/deployable from scratch
- [X] Code repository production-ready with comprehensive documentation inside `docs/`
- [ ] Thesis submitted on time (pending UIE deadline)
- [ ] Demonstration showcases: CLI inference, Streamlit dashboard, Arcade replay, voice mode

---

## Key Milestones

| Release | Date         | Milestone                     | Criteria                                                                           | Status |
| ------- | ------------ | ----------------------------- | ---------------------------------------------------------------------------------- | ------ |
| v0.5    | 2025-05-23   | Legacy Integration Complete   | Legacy codebase frozen, `legacy_version` branch preserved                          | ✅     |
| v0.6    | 2026-02-12   | Data Engineering Complete     | 4 clusters, 45k laps, 2025 held-out, HuggingFace published                         | ✅     |
| v0.7    | 2026-03-05   | Base Models Complete          | Lap Time MAE 0.4104s ✅ / Tire Deg TCN + MC Dropout ✅                              | ✅     |
| v0.8.1  | 2026-03-13   | Extended ML Models            | Overtake ✅ / SC ✅ / N15 MAE 0.487s / N16 AUC-ROC 0.7708 / N12B archived           | ✅     |
| v0.9    | 2026-03-17   | src/ Extraction + CLI + Radio | 7 agents extracted, CLI sim, radio corpus, HF lazy download, guard-rails           | ✅     |
| v0.8.2  | 2026-03-22   | NLP Radio Pipeline            | N17-N24: RoBERTa 0.84 acc / SetFit intent / BERT NER / pipeline P95 59.4ms         | ✅     |
| v0.10   | 2026-03-22   | Multi-Agent Operational       | N25-N31 all complete, Bahrain 2025 end-to-end demo ✅                              | ✅     |
| v0.11   | 2026-03-30   | RAG Integrated                | 2,279 chunks indexed, BGE-M3, `src/rag/` module complete                           | ✅     |
| v0.1.1  | 2026-04-09   | R1 CLI Wheel Release          | Tagged wheel on GitHub Releases, `uv tool install git+` works                      | ✅     |
| v0.12   | 2026-04-15   | Interfaces + Distribution     | FastAPI endpoints, FastMCP tools, Streamlit pages, Arcade replay (3 windows)       | ✅     |
| v0.13   | (none)       | Testing + Validation          | Descoped as standalone tag; testing folded into v1.0.0                             | ⤴️     |
| v1.0    | 2026-04-20   | Final Release (Software)      | Arcade MVP + multi-agent system tagged; thesis delivery on UIE calendar            | ✅     |

---

## Risk Mitigation

**Concept Drift (2024-2025):** Addressed via temporal features and cluster-based normalization. Continuous monitoring of model performance on 2025 data.

**LLM Latency:** Use quantized 7B models with INT8 precision. Target inference <2s. Fallback to smaller models if necessary.

**Kafka Streaming Reliability:** ~~Implement buffering and retry logic.~~ Descoped; only relevant if live telemetry extension is implemented post-TFG.

**Test Data Availability:** If 2025 race data incomplete, use late 2024 season as fallback test set.

---

## Success Metrics

**ML Models:**

- Lap Time: target MAE <0.3s. **Achieved MAE 0.4104s** (within <0.5s tolerance ✅)
- Tire Degradation: target R² >0.85. **Missed**. MAE 0.7078s on 2025 holdout (best compound C2 0.5501s)
- Sector Time: **descoped**
- Overtake Probability: target AUC-PR >0.50. **Achieved AUC-PR 0.5491, AUC-ROC 0.8758** ✅
- Safety Car Probability: reframed as soft prior. **Achieved AUC-PR 0.0723 (lift 1.67×), AUC-ROC 0.6411** ✅
- Battle Outcome TCN (N12B): archived. AUC-PR ~0.10, N12 LightGBM remains production ✅
- Pit Stop Duration (N15): **achieved P50 MAE 0.487s** (target <0.5s ✅)
- Undercut Success (N16): **achieved AUC-ROC 0.7708, AUC-PR 0.6739** (target >0.75 ✅)

**System Performance:**

- ~~Streaming latency: p95 <50ms~~ (descoped; optional extension)
- API throughput: >100 requests/second
- Test coverage: >70%
- Memory usage: <4GB

**User Interfaces:**

- Arcade frame rate: >30 FPS

---

## Next core releases (planned milestones)

[v2.7.19](https://github.com/VforVitorio/F1-StratLab/releases/tag/v2.7.19) adds checks for 18 Monte Carlo regression cases and fixes links to sections in the documentation.

[v2.7.18](https://github.com/VforVitorio/F1-StratLab/releases/tag/v2.7.18) was published on 2026-12-30. It shipped Telemetry session setup and Help, optional Arcade 3D and SL26 liveries, and fixes for replay cutoffs, radio timing and failed refreshes.

[v2.7.17](https://github.com/VforVitorio/F1-StratLab/releases/tag/v2.7.17) shipped faster replay preparation and cache validation. [v2.7.15](https://github.com/VforVitorio/F1-StratLab/releases/tag/v2.7.15) introduced local ChatGPT plan access for CLI, Arcade and Telemetry. [v2.7.16](https://github.com/VforVitorio/F1-StratLab/releases/tag/v2.7.16) corrected the package version metadata and test collection for that support. In [v2.7.11](https://github.com/VforVitorio/F1-StratLab/releases/tag/v2.7.11), published 2026-12-11, the root dependency lock dropped vulnerable `orjson` and Compose services began binding to loopback by default.

The remaining core milestones are tracked on GitHub. Versions are targets.

**Numbers here are provisional by construction.** `release-please` derives the published version
from the commits that actually land, so a sprint that ships first consumes the next number. That
already happened once: the milestone below was planned as v2.5.0 and v2.5.0 shipped the
decision-memory rendering instead. When a planned number is taken, renumber here rather than
letting the roadmap contradict the CHANGELOG.

| Version | Milestone | What it adds |
|---|---|---|
| **v2.8.0** | Rival Agent | A new, additive LangGraph node that estimates how nearby rivals may respond to each candidate action (pit window, compound, undercut/overcut) and feeds it to the orchestrator. Recommendations move from reactive to anticipatory. The six existing agents are untouched. |
| **v3.0.0** | Live race inference | Real-time ingestion over the OpenF1 WebSocket (the `lap_state` contract is unchanged, so agents and orchestrator don't change). |

## Pre-TFM maintenance gate

Do not begin Rival Agent implementation until the core repository has no unresolved
bug, security, correctness, performance-regression, or audit issues. Resolve each issue
on `main` with the required checks green, or close it only after an evidence-backed
decision that the proposed code change is not planned. Keep unscheduled feature and
ecosystem proposals in the roadmap rather than treating them as current maintenance.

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

## Deferred proposals

The following work is not scheduled in the current release train. Related issues
remain linked for their original evidence and acceptance detail.

| Proposal | Preserved scope | Revisit when |
|---|---|---|
| PitLab data contract ([#248](https://github.com/VforVitorio/F1-StratLab/issues/248)) | Define ingestion and preparation for stages 1–2 with a shared facade, builders, stable source identity, and manifests for preview joins. Reuse the data-root contract in #175 and extraction work in #247. The v3.0 proposals above preserve the training and registry requirements from #189. | The PitLab repository is approved and its first ingestion deliverable is scheduled. |
| Hugging Face organization migration ([#246](https://github.com/VforVitorio/F1-StratLab/issues/246)) | Move `VforVitorio/f1-strategy-dataset` to the `f1stratlab` organization, separate model weights from the dataset, update the loader, and document redirects. Preserve the immutable revision pins delivered in #294. | The organization migration is approved and can be verified against a clean install. |
| Long-horizon strategy research ([#648](https://github.com/VforVitorio/F1-StratLab/issues/648), [#649](https://github.com/VforVitorio/F1-StratLab/issues/649), [#650](https://github.com/VforVitorio/F1-StratLab/issues/650), [#651](https://github.com/VforVitorio/F1-StratLab/issues/651)) | Keep the dependency order explicit. First calibrate separate safety-car and virtual-safety-car assumptions against the 71-race corpus in #649. Then assess pre-race contingency tables, per-lap lookup, refresh conditions, and validation against 1,810 stops in #650. Study target-car traffic and rejoin costs by circuit in #651, including extension from a pair to a train. Keep traffic valuation separate from the five-lap stop decision in #724. The MONITOR layer is not part of this proposal. | Rival Agent is shipped and the required evidence can be collected without delaying the TFM. |
| CLI distribution options ([#238](https://github.com/VforVitorio/F1-StratLab/issues/238), [#295](https://github.com/VforVitorio/F1-StratLab/issues/295), [#297](https://github.com/VforVitorio/F1-StratLab/issues/297)) | For #238, move the CLI into `src/f1_strat_manager/cli/` and verify the distribution before changing entry points. Switch `f1-sim` only after golden-output parity and explicit approval. For #295, compare a Tauri shell with a `uv`-managed FastAPI backend and verify a clean install with React, ML dependencies, Whisper, and Qdrant. For #297, publish to PyPI with trusted publishing and provenance only after a real install from the release wheel works. Current support remains the GitHub release wheel and `uv tool install`. | A release goal or user need requires a new distribution target. |
| PITWALL parity and radio presentation ([#287](https://github.com/VforVitorio/F1-StratLab/issues/287), [#1075](https://github.com/VforVitorio/F1-StratLab/issues/1075)) | For #287, wait until the pit wall and agent cards are in the web app, then compare web replay with the native circuit using measured parity and seek latency before choosing one surface. For #1075, establish radio-event keys that remain stable after insertions and distinguish legitimate duplicate rows before adding per-row mount or hover motion. | A unified web replay or radio animation is scheduled. |
| Radio model refresh criteria ([#307](https://github.com/VforVitorio/F1-StratLab/issues/307)) | Preserve the current NER baseline of span-F1 0.4151 and its four weak classes. Any refresh must meet span-F1 0.70 on the reserved GOLD set. Keep core regulation checks in #193; Audi, Cadillac, Madring, and Manual Override vocabulary expansion belongs to the future RadioGate corpus. | A radio-model or RadioGate refresh is scheduled. |
| Rich-profile wake gate ([#1201](https://github.com/VforVitorio/F1-StratLab/issues/1201)) | The no-LLM admissibility gate and manual override shipped in #1242 and main promotion #1267. Rich mode remains ungated until a one-race cold-wake parity and cost measurement is approved; the proposed measurement uses about 25 paid LLM calls. | A paid measurement is authorized and has a measurable acceptance target. |

Why that order: the surface came first because it is *same data, better face*, which carries low
risk and reuses what v2.0.0 already built. v3.0.0 is *new data, in real time*, and depends on a live
source and its reliability. Polishing the surface before plugging in the live feed means there is
somewhere good to render the data once it arrives.

Superseded: "Modern frontend" was planned here as v1.6.0 and **shipped as v2.0.0** on 2026-07-21.

Shipped: "Arcade, modernized" was planned here as v2.6.0 and **shipped on 2026-08-29**, as PITWALL:
two desktop windows in React hosted in a platform webview, running alongside the pyglet replay. What
shipped is narrower than the row promised in one respect and wider in another. It is not a web app
and never opens a browser, and it also carried a design pass over the replay, every one of the 70
rounds of 2023 to 2025 loading from the menu, and a round of startup and per-lap cost work.

It also carries one thing the row did not promise at all, and the row is corrected rather than the
release renamed. "Same data, better face" is the reason the milestone was cheap, and the PIT EXIT
card is a new model output on the glass: it answers what position a stop taken on this lap rejoins
in and which cars land either side. It went in here because the whole surface was being rebuilt
around it, and moving the same card through a second release would have meant touching the same
five files twice.

### Rival Agent response forecasts (v2.8.0)

If we pit now, will a nearby rival cover the stop or stay out? The Rival Agent will estimate responses to each candidate action using only information available at decision time. The orchestrator can then compare strategies with and without those forecasts. Use 2024 and 2025 telemetry and recorded stops to evaluate observed responses. For each race, only one action actually occurred. Report simulated alternatives separately and keep training races out of the evaluation set.

Research options include next-move classification, lap sequences, rival profiles and anomaly detection, stop labels at scale, a neural approximation of Monte Carlo, a reinforcement learning benchmark and retrieval of similar race states. Evaluate these separately from the baseline.

## Post-TFG: F1 StratLab ecosystem (planned, not committed scope)

Beyond the core releases above, F1 StratLab is planned to grow from a single repo into an **ecosystem** of dedicated public repositories plus Hugging Face artifacts (under the `f1stratlab` org). High-level only here; detailed planning is kept outside the public roadmap.

| Initiative | Repo | What it adds |
|---|---|---|
| LLM LoRA | `gridmind` | Unsloth LoRA fine-tune of a Gemma-family LLM on an F1 text corpus (`f1stratlab/f1-domain-corpus`) for F1-specific strategy reasoning. |
| Race-time bot | `box-bot` | Automated X/Twitter account narrating the orchestrator live during a GP. |
| Radio NLP | `radiogate` | Large-scale F1 team-radio NLP corpus (`f1stratlab/f1-team-radio-corpus`) with auto-labelling and a novel deception/bluffing signal. |
| MLOps studio | `pitlab` | Button-driven data-engineering + retraining dashboard (download → merge → inspect → retrain), clustering-aware, progressive per-GP. |
| Real-time inference | core | Live OpenF1 WebSocket ingestion. |
| 2026 compatibility | core | Deferred beyond the TFM. Review circuit clusters, compound labels, model drift and retraining with practice, qualifying, sprint and historical data. |

These map to the eight future-work lines in the thesis ([`documents/thesis/`](documents/thesis/)). Each non-core repo, since its name does not contain "f1stratlab", states explicitly in its README/description that it is part of the F1 StratLab ecosystem.

---

**Last Updated:** December 30, 2026
**Version:** 1.19 (updates the pre-TFM audit order and security review)
