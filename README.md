# NPC Studio

NPC Studio is an independent application for roleplaying, interactive storytelling and game development. Each character has one persistent life within a world, shared across users. The first release includes a sample world called Greyhaven. See the [implementation plan](PLAN.md) for the original design.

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

## Running the app

From this repository run `./run-podman.sh` for local use. For phones on your trusted LAN, run the following with your current computer address.

```bash
STUDIO_HOST=127.0.0.1 ./run-podman.sh
```

Open [chat](http://127.0.0.1:8780/), [admin](http://127.0.0.1:8780/admin) or [interactive API docs](http://127.0.0.1:8780/docs). Replace the address with 127.0.0.1 for loopback. The server uses plain HTTP. Keep off the public internet. Browser sessions last twelve hours. Use a unique admin password. The initial random password is in the startup output, also available via `podman logs npc-studio` while that first container is running. Change it in Settings. Stop the container with `podman stop npc-studio`. To replace a forgotten password, restart with `./run-podman.sh --reset-password`, using the same address and data directory. This retains the worlds.

The launcher accepts STUDIO_HOST, STUDIO_PORT, STUDIO_DATA, STUDIO_NAME, LLAMA_URL and OLLAMA_URL. Default model endpoints are http://127.0.0.1:18080 and http://127.0.0.1:11435. Select models globally in Settings or override on an individual character. The model servers stay on loopback. Idle sessions close after 60 minutes by default. An admin can end sessions sooner. Restarting pauses autonomous play. Open sessions retain their participants until ended or expired.

## JSON and recovery

Data lives under data/worlds. The app maps usernames to generated IDs so names cannot become filesystem paths. Each character has separate profile, backstory, personality, rules, knowledge, goals, foundational, memories, relationships and inventory JSON documents. Portrait uploads are stored as data URLs in profile.json. Each user's conversations folder groups JSON transcripts by character. The canonical group transcript is stored once per session. Timestamps use UTC. A pending journal replays interrupted multi-file writes at startup.

Use a single process per data folder. Make external edits only with the app stopped. Preserve IDs and shapes. For a consistent backup stop the container, then copy the entire data directory, including config, pending journal if present, and worlds. Keep backups private. Restore into an empty folder and start with STUDIO_DATA pointing to the restored copy. Startup also restores the saved admin password hash.

## Chat API

Use the same username throughout. Usernames are case insensitive. This example needs curl and jq. Select an available character and send a message.

```bash
base=http://127.0.0.1:8780/api/v1/worlds/default
curl -fsS --json '{"username":"Robin"}' "$base/users"
npc=$(curl -fsS "$base/state" | jq -r '[.npcs[] | select(.busy == false)][0].id')
session=$(curl -fsS --json "{\"username\":\"Robin\",\"npcs\":[\"$npc\"]}" "$base/sessions" | jq -r .id)
curl -fsS --json '{"username":"Robin","speech":"Who keeps the lighthouse?","action":"Unfolds a map."}' "$base/sessions/$session/messages"
curl -fsS "$base/sessions/$session/messages?username=Robin"
```

Repeat the final GET while busy is true. The partial field contains provisional speech. Only messages in the transcript have been committed. Reconnect in the browser as Robin or use `GET /state?username=Robin` to see session IDs. Use `POST /sessions/{id}/end` with the username to release participants. See [example.py](example.py) for a complete Python client using the standard library.

Send an offer via `POST /sessions/{id}/trade` with username, a unique request_id, operation set to offer, target participant ID and give and want maps of object IDs to positive quantities. For gifts leave want empty. Accept and reject require the incoming offer_id instead of terms. A counter includes offer_id and new terms. Reuse the same request_id only when retrying the same operation. In chat, trust the structured offer status and actual inventory even if a character's words differ.

## Verification

Use Python 3.13 with requirements.txt and pytest installed. Run `python3 -m pytest -q`. Tests use disposable worlds and offline provider streams. The application stores all memories, but sends a bounded recent selection to the model to fit local context limits. The private recall checkbox limits acquired memories and model-developed relationships and goals to the same group. It cannot retract what a participant has already seen.
