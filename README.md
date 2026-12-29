# NPC Studio

NPC Studio is an independent application for roleplaying, interactive storytelling and game development. Each character has one persistent life within a world, shared across users. The project is currently at the design stage. See the [implementation plan](PLAN.md).

## Three interfaces

- **Admin** manages worlds, characters, portraits, relationships, rules, knowledge, object types and inventories. Inspect or edit memories, browse every transcript and inspect model requests and responses. Start, step, run and end NPC conversations.
- **Chat** lets someone enter a username, choose one or more available NPCs and return to previous conversations. Combine a messaging layout with portraits, availability, expandable public character sheets, inventory and trading on desktop and mobile.
- **REST API** powers the web chat and provides the same capabilities to curl, Python and game clients. Publish OpenAPI documentation and working examples.

## Character agency

Administrators define identity, personality, backstory, foundational memories, rules, knowledge and the nature of relationships. Keep these records separate from evolving state. The model decides what an interaction means, what to remember, and whether to revise beliefs, relationships, promises or goals. Remembering nothing is valid. Saving the transcript is unconditional.

A character can refer to other users when relevant unless its rules forbid it. Build its context from its own knowledge, memories, relationships and the conversation it witnessed. Never provide unrestricted access to other transcripts. Enforce structured restrictions on access to records before building requests. Free-form instructions alone cannot guarantee secrecy.

## Conversations

An NPC can occupy only one active session within a world. A user can talk to one NPC or a group. An admin can convene two or more NPCs without a user. Each model independently chooses whether to speak, perform a narrated action, remain silent or leave. Leaving frees that NPC immediately.

NPC-only sessions support manual stepping and autonomous play with a configurable round limit. Record real-world timestamps in UTC and display them in local time. Give characters a sense of elapsed time since prior meetings. Reserve fictional calendars for later.

## Dialogue, actions and possessions

Keep spoken dialogue, visible actions and structured transactions separate. For example, a merchant can hold up a ring and say “Three coins.” The buyer keeps their coins until a trade is accepted and validated.

Admins define object types across the world with a name and optional description. Both users and NPCs hold quantities of these types. Support gifts, purchases, sales, barter, rejection and counteroffers. The model chooses NPC terms and acceptance. The application verifies ownership, quantities and consent before recording a transfer.

## Operations

Start with one default world. Scope all characters, user histories, objects, sessions and transactions by world from the first release. No simulator dependency or shared data directory.

Support llama.cpp and Ollama, runtime provider and model selection, per-character overrides, streaming responses and admin-only model inspection. Run in rootless Podman with configurable LAN access.

Generate a random admin password on first launch, display it once in the operator terminal and persist only a password hash. Allow password changes and an explicit launch option to generate a replacement and revoke earlier admin sessions. Ordinary usernames have no passwords in the prototype. Anyone who knows a username can impersonate its owner, read their history and spend their possessions. Use only on a trusted network.
