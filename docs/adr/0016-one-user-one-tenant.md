# ADR-0016: One user is one tenant in the first release

Status: accepted, 30 December 2026

## Context

Shared workspaces need roles, invitations and an owner who can leave. Nobody has asked for them yet, and a mistake there
exposes one person's finances to another.

## Decision

Every private record belongs to a user, every query filters by that user, and another person's id answers 404. A test
compares its list with the API contract, so a new route cannot be forgotten. Teams wait until they are needed.

## Consequences

Simple and easy to check. Adding workspaces later means a new owner column on each private table.
