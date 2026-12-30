# Spec Delta

## Purpose

Let visitors choose a real telemetry session or learn the webapp safely with local examples.

## ADDED Requirements

### Requirement: Optional invitation
Home SHALL offer Start and Skip inline without taking focus, blocking navigation or waiting for the session index. Help SHALL allow unlimited tutorial launches from every product route.

#### Scenario: Fresh profile and return
- **WHEN** a visitor opens a deep link and then visits Home without an acknowledgement
- **THEN** only Home offers the invitation and neither page opens a dialog automatically
- **WHEN** the visitor selects Skip or Start
- **THEN** the app remembers acknowledgement in `f1sl.onboarded.v1` across reloads when storage works, with an in-memory fallback otherwise
- **AND** Skip leaves Home usable and Start offers setup or the tutorial without saving a selection

#### Scenario: Explicit replay
- **WHEN** a visitor chooses Help before or after acknowledgement
- **THEN** the tutorial starts at stop one without opening setup or changing acknowledgement

### Requirement: Explicit session preferences
Setup SHALL reuse Year, GP, Session and Drivers with existing dependencies and persist only on explicit Apply.

#### Scenario: Cancel or unavailable catalog
- **WHEN** a selection changes before Apply or the catalog fails
- **THEN** only normal selector lookups may run, invalid choices cannot be applied and the visitor can exit or start the tutorial without changing Home, preferences or recent sessions

#### Scenario: Apply and return
- **WHEN** the visitor applies a valid year, GP and session with optional drivers
- **THEN** Home uses the choice now and on reload when storage works, without launching a route or recording a recent session
- **AND** a changed session may reuse one existing prewarm, with no second warmup or automatic comparison on Compare entry
- **AND** failed storage or warmup leaves the current selection usable

#### Scenario: Conflicting defaults
- **WHEN** saved choices are stale or conflict with a route URL
- **THEN** the app ignores invalid defaults and their dependents and preserves the route's own search semantics
- **AND** a non-2025 Home selection cannot launch a silently remapped Strategy scenario

### Requirement: Isolated tutorial
The tutorial SHALL show six skippable stops using inert real UI components and deterministic local 2025 data. Welcome and setup SHALL remain outside the count.

#### Scenario: Walkthrough without services
- **WHEN** the visitor advances with backend and provider access unavailable
- **THEN** the preview shows Dashboard lap selection, Compare replay, Model Lab selection, Strategy recommendations for 2025, Race Analysis tyres and Chat examples in order
- **AND** Chat explains the applicable provider context and immediate live send behavior
- **AND** opening, interacting with or closing the preview initiates zero API, authentication, warmup, model or live analysis actions

#### Scenario: Preserve work
- **WHEN** the visitor opens Help over a conversation with an unsent draft or a configured workspace and exits by Skip, Escape or Finish
- **THEN** the same mounted workspace retains its URL, history, scroll, draft, selections and results with no tutorial writes to live stores or persistent storage
- **AND** focus returns to the launcher or its visible Home fallback

### Requirement: Accessible guidance
The dialog SHALL contain keyboard focus, announce the current step and provide keyboard access to Back, Next, Skip and Finish as applicable. It SHALL respect reduced motion.

#### Scenario: Moving target
- **WHEN** the step changes in either direction, content settles, the preview scrolls or the viewport resizes
- **THEN** the previous ring clears and the new ring tracks only the current visible target inside the preview
- **AND** the card stays reachable without covering the target on desktop or mobile, with no animated transitions under reduced motion

#### Scenario: Unresolved target
- **WHEN** the target is missing, hidden or duplicated
- **THEN** no stale ring appears and the same step remains readable and navigable without automatic skipping
