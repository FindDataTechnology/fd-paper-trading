# reference-data Specification

## Purpose

Defines how the trading domain resolves an instrument and its relationships from real reference sources — 知验台's finance ontology/graph, `fd-open-data-mcp` entity resolution, and `fd-business-data-mcp` graph reads — and what the service does when a source is unavailable or silent.

## Requirements

### Requirement: Instrument reference resolution

The system SHALL resolve a requested symbol to an instrument reference drawn from the finance ontology's instrument master (知验台), falling back to `fd-open-data-mcp` entity resolution when the master has no entry. A resolved instrument SHALL expose its asset class, code, display name, venue, quote currency and precision. A symbol that neither source resolves SHALL be reported as unknown; the service SHALL NOT synthesize an instrument.

#### Scenario: Ontology entry resolves

- **WHEN** a symbol exists in the finance ontology's instrument master
- **THEN** the service returns that instrument with its declared asset class and venue

#### Scenario: Fallback to entity resolution

- **WHEN** the finance ontology has no entry for a symbol but `fd-open-data-mcp` resolves the entity
- **THEN** the service returns an instrument derived from the resolved entity
- **AND THEN** the response discloses which source resolved it

#### Scenario: Neither source resolves

- **WHEN** no reference source resolves a symbol
- **THEN** the service reports an unknown instrument and creates no tradable reference

### Requirement: Relationship enrichment

The system SHALL enrich an instrument with relationships available from reference sources: its venue, issuer/company, industry/sector, and tracked index where declared. Relationships SHALL come from 知验台's ontology graph and `fd-business-data-mcp`'s entity graph; the service SHALL NOT invent an edge absent from those sources.

#### Scenario: Instrument carries its venue and industry

- **WHEN** an instrument has a `traded_on` or `listed_as` relation to a venue and a `belongs_to` relation to an industry
- **THEN** the instrument detail reports that venue and industry

#### Scenario: Missing relation is omitted, not guessed

- **WHEN** no source declares an instrument's industry
- **THEN** the instrument detail omits the industry rather than assigning a default

### Requirement: Reference data degradation is visible

When a reference source is unreachable or returns no data, the system SHALL degrade explicitly: it SHALL either serve the last known good reference with its age disclosed, or report the instrument as unresolved. It MUST NOT fabricate an instrument or silently substitute the synthetic dev universe in production.

#### Scenario: Ontology source down

- **WHEN** the finance ontology read face is unreachable
- **THEN** the service serves the last known good reference with its as-of age, or reports unresolved if none exists
- **AND THEN** the response marks the reference as degraded

#### Scenario: No silent synthetic substitution

- **WHEN** the configured reference source cannot resolve a real symbol in a production deployment
- **THEN** the service does not return a synthetic instrument in its place

### Requirement: Reference provenance and freshness

Every reference response SHALL carry its source name and an as-of marker (content version or fetch time). A reference older than the configured freshness bound SHALL be marked stale and SHALL be reported as such to callers that rely on it for order acceptance.

#### Scenario: Stale reference is marked

- **WHEN** a reference older than the freshness bound is returned
- **THEN** the response marks it stale with its as-of age

#### Scenario: Reference cites its source

- **WHEN** any instrument reference is returned
- **THEN** the response names the reference source that produced it
