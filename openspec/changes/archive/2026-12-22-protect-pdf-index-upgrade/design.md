## Context

The source checksum cannot detect changes in PDF extraction. The four pinned documents produced 818 different chunk hashes across 2,862 positions.

## Goals / Non-Goals

Prevent mixed collections. Leave live queries and stored data alone.

## Decisions

Compare existing hashes with the current chunks during the existing pass. Allow a subset for interrupted builds and additional seasons. A parser version check would reject compatible output.

## Risks / Trade-offs

An incompatible index needs an explicit rebuild. Keep a backup before using the destructive rebuild option.
