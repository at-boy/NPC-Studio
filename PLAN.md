# Implementation plan

Proposed implementation using Python, FastAPI, a responsive web client and JSON persistence. Work in separate feature branches with independent review and integration tests. Keep all test worlds disposable.

## 1. World storage and administration

Create a default world, versioned JSON schemas, admin authentication and startup recovery. Use generated IDs for paths, keeping editable names in records. Reject path traversal and cross-world references. Keep private data outside the static web root.

```text
data/
  config/{authentication,providers}.json
  worlds/<world-id>/
    world.json
    knowledge.json
    rules.json
    objects.json
    npcs/<npc-id>/
      profile.json
      backstory.json
      personality.json
      rules.json
      knowledge.json
      inventory.json
      goals.json
      memories/{foundational,acquired}.json
      relationships/{users,npcs}/<id>.json
      portrait.webp
    users/<user-id>/
      profile.json
      inventory.json
      conversations/<npc-id>/<session-id>.json
    sessions/<session-id>/{session,transcript}.json
    transactions/<transaction-id>.json
    model-logs/<request-id>.json
```

Store the user-visible messages for each conversation under the username's stable ID, indexed by NPC. Rebuild these JSON histories from the canonical transcript and membership intervals. Preserve shared message IDs so group messages appear once. Keep NPC-only conversations in the admin archive.

**Acceptance** — Restart without losing edits. Verify password replacement, rejected admin access, and isolation with two test worlds containing identical names.

## 2. First playable conversation

Build admin character editing, username entry, roster, session creation, chat and history. Route the web client through the same versioned API as external clients. Provide working curl and Python examples. Connect both providers with streaming, cancellation and private diagnostics.

Suggested route prefix is `/api/v1/worlds/{world_id}`. Begin with `GET npcs`, `POST sessions`, `POST sessions/{id}/messages`, `GET sessions/{id}/messages` and `POST sessions/{id}/end`. Keep admin operations separately authenticated.

**Acceptance** — Use the browser and Python to resume the same chat after restart. Confirm that speaking and narrated actions render separately. A failed generation must never appear as a finished response.

## 3. Shared memory and relationships

Accept structured model choices for visible dialogue, actions, memory updates and relationship changes. Validate ownership and allowed fields. Keep private interpretations out of the public stream. Link acquired memories to their source interaction. Give admins inspection and correction tools.

**Acceptance** — A character can recall meeting another user, respect an explicit restriction on reading that memory, and choose to save nothing. A user cannot rewrite foundational rules via chat.

## 4. Group sessions and autonomous conversations

Reserve requested NPCs together or return a busy response without partial reservations. Proposed round semantics give each participant one independent decision from the same opening conversation snapshot. Commit in stable order. A silent choice counts as a turn. In user groups, one message initiates one round. In NPC-only groups, one manual step runs one round. Autonomous play uses the same operation until paused, ended, below two participants or at the configured cap. Allow the admin to end a session and recover abandoned reservations.

**Acceptance** — Race overlapping group requests, test voluntary departures, pause and restart, and demonstrate that silence cannot cause an unlimited generation loop.

## 5. Inventory and trading

Add catalogue and inventory editors, visible offers and explicit acceptance. Use world-scoped locking, atomic file replacement and a recoverable transaction journal for multi-file transfers. Recheck both inventories at acceptance. Use idempotent request IDs to prevent duplicate spending.

**Acceptance** — Exercise gifts, purchases, barter, counteroffers, stale offers and recovery during a transfer. Verify that dialogue alone never moves an item.

## 6. Release checks

Exercise mobile and desktop layouts, both model providers, admin history, model inspection and API examples against a disposable rootless Podman deployment. Verify backup and restore, session recovery and world isolation. Document startup, password replacement, LAN setup and the limits of username-only identity.
