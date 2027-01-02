# Welcome to F1 StratLab

> Open-source Formula 1 race-replay system. Six specialist agents provide evidence to an orchestrator that compares eligible strategy actions and returns a recommendation. Shipped under Apache-2.0.

Start with the [installation guide](#/getting-started) or use the [architecture map](#/architecture) to trace a strategy decision. The [project site](https://f1stratlab.com/) introduces the product. A separately hosted [DeepWiki](https://deepwiki.com/VforVitorio/F1-StratLab) offers another view of the repository.

## The system at a glance

```mermaid
graph TD
    subgraph Sources["Race data"]
        FF[FastF1 sessions]
        OF1[OpenF1 radios]
        RCM[Race Control messages]
    end

    subgraph Engine["Replay engine"]
        RRE[RaceReplayEngine]
        RSM[RaceStateManager]
    end

    subgraph Models["ML core · 7 models"]
        M1[Pace XGBoost · N06]
        M2[Tire TCN · N07-N10]
        M3[Overtake LightGBM · N12]
        M4[Safety-car LightGBM · N14]
        M5[Pit duration HistGBT · N15]
        M6[Undercut LightGBM · N16]
        M7[Circuit clusters · N03]
    end

    subgraph Agents["Specialist agents · 6"]
        A1[Pace · N25]
        A2[Tire · N26]
        A3[Race Situation · N27]
        A4[Pit Strategy · N28]
        A5[Radio · N29]
        A6[RAG · N30]
    end

    ORCH[N31 Strategy Orchestrator]

    subgraph Surfaces["Operator surfaces"]
        CLI[Headless CLI]
        ARC[Arcade dashboard]
        STR[React web app]
    end

    Sources --> RRE
    RRE --> RSM
    RSM --> ORCH
    Models -.consumed by.-> Agents
    Agents -->|structured outputs| ORCH
    ORCH -->|recommendation| CLI
    ORCH -->|recommendation| ARC
    ORCH -->|recommendation| STR
```

Replay data feeds the per-lap state. The orchestrator routes specialist work, scores eligible actions with Monte Carlo, and returns recommendations to the CLI, Arcade, or web API.

## What lives where

The narratives on this site stop at the contract level. For per-file source browsing, use the separately hosted [F1 StratLab DeepWiki](https://deepwiki.com/VforVitorio/F1-StratLab). Its availability and update timing are external to this repository.

## Project status

| Component | Version | Status |
|---|---|---|
| Multi-agent orchestrator (N31) | v1.0.0 | shipped |
| Arcade three-window MVP | v1.0.0 | shipped |
| Benchmark suite (Chapter 5) | v1.1.0 | shipped |
| Release automation (`release-please`) | v1.1.0 | shipped |
| Current release | [v__DOCS_VERSION__](https://github.com/VforVitorio/F1-StratLab/releases/latest) | shipped |

F1 StratLab was defended as a Final Degree Project in June 2026, graded 10/10 with Distinction (Matricula de Honor) and unanimously recommended by the tribunal for publication as a research article. Development continues past the defence: the React front-end migration is complete (v2.0.0, the React web app replaced Streamlit as the post-race UI) alongside ongoing correctness hardening across the multi-agent pipeline. See the [project changelog](https://github.com/VforVitorio/F1-StratLab/blob/main/CHANGELOG.md) for the full history.
