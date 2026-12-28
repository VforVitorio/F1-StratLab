## ADDED Requirements

### Requirement: Optional 3D companion
Arcade SHALL let users select a read-only 3D companion in the initial form while preserving its existing strategy and PITWALL behavior.

#### Scenario: Opt in
- **WHEN** a supported 2025 race starts with Strategy and 3D enabled
- **THEN** Arcade starts one Circuit follower on the existing local stream and keeps just one strategy connector

#### Scenario: Default and unavailable choices
- **WHEN** 3D is off or Strategy is disabled
- **THEN** the ordinary Arcade launch does not start Circuit
- **AND** an unavailable requested layout or installation is explained before preparation

#### Scenario: Failure and shutdown
- **WHEN** the local stream cannot start or the optional process fails
- **THEN** core replay and strategy remain independent of Circuit
- **AND** ending the replay cleans up its own companion without terminating unrelated processes

#### Scenario: Focus and optional SL26 livery
- **WHEN** a driver and an optional rival are selected
- **THEN** the first visible frame follows the primary driver
- **AND** the viewer can choose team paint or SL26 before the race and change it in the 3D window
- **AND** only the locally followed car uses SL26 and sporting identity remains unchanged
