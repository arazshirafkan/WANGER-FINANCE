# ADR-0019: Administrators see the service, not the money

Status: accepted, 30 December 2026

## Context

Support needs to see whether an account works. It does not need to see what somebody owns.

## Decision

A role is given on the server's command line, never in the browser and never by default. The administration routes require the
role and an active second factor. They show accounts, plans, sources, jobs and counts, never holdings, amounts or
notes. Every change is written to the audit log.

## Consequences

An administrator with database access can still read everything; [SECURITY](../../SECURITY.md) says so.
