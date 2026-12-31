# NPC Studio

NPC Studio is an independent application for roleplaying, interactive storytelling and game development. Each character has one persistent life within a world, shared across users. The first release includes a sample world called Greyhaven. See the [implementation plan](PLAN.md) for the original design.

## Quick start on Linux

Use the `main` branch of [NPC Studio](https://github.com/at-boy/NPC-Studio). Run the application commands from the directory containing `run-podman.sh`. A fresh installation creates **Greyhaven** with Mira Vale, Rowan Flint and Nessa Reed. The [Bellwater study](#running-the-phase-21-bellwater-study) uses a separate, privately prepared world. No saved worlds, player accounts or model weights come with the code.

### 1. Start a model server

For the single-GPU example you need a Vulkan build of llama.cpp with `llama-server` on your PATH and a local Qwen3.5 GGUF. Set `MODEL` to your file. In the first terminal, run the following and leave it open.

```bash
MODEL="$HOME/models/Qwen3.5-4B-Q4_K_M.gguf"
llama-server -m "$MODEL" --host 127.0.0.1 --port 18080 \
  -ngl 99 -dev Vulkan0 --split-mode none --parallel 3 --ctx-size 24576 \
  --alias live-qwen35 --reasoning-budget 0
```

This example allocates 8,192 context tokens per slot. If a compatible server is already running, reuse it. In a second terminal, check that the server is ready and lists the default alias `live-qwen35`.

```bash
curl -fsS http://127.0.0.1:18080/health
curl -fsS http://127.0.0.1:18080/v1/models
```

### 2. Start NPC Studio

Use Bash and rootless Podman as your normal user. The first build needs internet access to download the Python image and dependencies. In the second terminal, from the repository root, run

```bash
podman info
./run-podman.sh
```

The launcher builds the current checkout and starts one server in the foreground. It uses host networking and listens on loopback. **Keep the terminal private.** On first launch it prints the initial admin password.

### 3. Sign in and test a conversation

1. Open [Admin](http://127.0.0.1:8780/admin), sign in with the generated password and change it in **Settings**. Check **Model routing** if your endpoint or model differs from the example.
2. Open [Chat](http://127.0.0.1:8780/), choose Greyhaven and select **Register a new player**.
3. Approve the request in **Admin → Users** for Greyhaven. Sign in to Chat, select an available character at your location and send a greeting.
4. If the character does not reply, check **Model logs** and the model server terminal. The web interface can start even when inference is unavailable. The [interactive API docs](http://127.0.0.1:8780/docs) are on the same server.

### 4. Stop, restart and update

Run `podman stop npc-studio` from another terminal. Use `./run-podman.sh` again with the same data directory to resume. The model server runs separately. Stop it with Ctrl+C in its own terminal when finished.

Before updating, stop the app and [back up the entire data directory](#json-and-recovery). After updating the checkout, rerun the launcher to rebuild. To replace a forgotten admin password, start with `./run-podman.sh --reset-password` using the same data directory. This retains the worlds and prints a new password.

### Alternative launch with Python 3.13

On Linux you can run the same application directly. Use one process per data folder. Stop the Podman version first. Run the setup commands once and repeat the final command to restart. Stop with Ctrl+C.

```bash
umask 077
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
STUDIO_DATA="$PWD/data" .venv/bin/python -m uvicorn server:app --no-access-log --host 127.0.0.1 --port 8780
```

## Three interfaces

- **Admin** manages worlds, characters, portraits, relationships, rules, knowledge, object types and inventories. Inspect or edit memories, browse every transcript and inspect model requests and responses. Start, step, run and end NPC conversations.
- **Chat** lets someone choose a world, sign in, select one or more available NPCs and return to previous conversations. Combine a messaging layout with portraits, availability, expandable public character sheets, inventory and trading on desktop and mobile.
- **REST API** powers the web chat and provides the same capabilities to curl, Python and game clients. Publish OpenAPI documentation and working examples.

## Character agency

Administrators define identity, personality, backstory, foundational memories, rules, knowledge and the nature of relationships. Keep these records separate from evolving state. The model decides what an interaction means, what to remember, and whether to revise beliefs, relationships, promises or goals. Remembering nothing is valid. Saving the transcript is unconditional.

A character can refer to other users when relevant unless its rules forbid it. Build its context from its own knowledge, memories, relationships and the conversation it witnessed. Never provide unrestricted access to other transcripts. Enforce structured restrictions on access to records before building requests. Free-form instructions alone cannot guarantee secrecy.

## Conversations

An NPC can occupy only one active session within a world. A user can talk to one NPC or a group. An admin can convene two or more NPCs without a user. Each model independently chooses whether to speak, perform a narrated action, remain silent or leave. Leaving frees that NPC immediately.

Administrator-staged NPC sessions support manual stepping and autonomous play with no default limit. An administrator may set a stopping point for a staged experiment. Spontaneous conversations have no turn limit. Record real-world timestamps in UTC and display them in local time. Give characters a sense of elapsed time since prior meetings. Reserve fictional calendars for later.

## Dialogue, actions and possessions

Keep spoken dialogue, visible actions and structured transactions separate. For example, a merchant can hold up a ring and say “Three coins.” The buyer keeps their coins until a trade is accepted and validated.

Admins define object types across the world with a name and optional description. Both users and NPCs hold quantities of these types. Support gifts, purchases, sales, barter, rejection and counteroffers. The model chooses NPC terms and acceptance. The application verifies ownership, quantities and consent before recording a transfer.

## Operations

Start with one default world. Scope all characters, user histories, objects, sessions and transactions by world from the first release. No simulator dependency or shared data directory.

Support llama.cpp and Ollama, runtime provider and model selection, per-character overrides, streaming responses and admin-only model inspection. Run in rootless Podman with configurable LAN access.

Generate a random admin password on first launch, display it once in the operator terminal and persist only a password hash. Allow password changes and an explicit launch option to generate a replacement and revoke earlier admin sessions. Player credentials are separate from administration and scoped by world. Use only on a trusted network.

## Network, storage and model settings

For phone access, stop the local instance and supply your computer's current LAN IPv4 address. Use the same address in the phone browser in place of `127.0.0.1`. The app serves plain HTTP. Use a trusted network and keep the model endpoints on loopback.

```bash
read -r -p "Computer LAN IPv4 address: " lan_ip
STUDIO_HOST="${lan_ip:?Enter the computer address}" ./run-podman.sh
```

| Launcher variable | Default | Purpose |
| --- | --- | --- |
| `STUDIO_HOST` | `127.0.0.1` | Address on which the app listens |
| `STUDIO_PORT` | `8780` | Browser and API port |
| `STUDIO_NAME` | `npc-studio` | Container name to use with `podman stop` |
| `STUDIO_DATA` | `./data` in the checkout | Private storage mounted at `/data`. Use a dedicated absolute path outside Git for custom storage |
| `LLAMA_URL` | `http://127.0.0.1:18080` | Default llama.cpp endpoint |
| `OLLAMA_URL` | `http://127.0.0.1:11435` | Default Ollama endpoint |

In **Admin → Settings → Model routing**, choose **Single server** for one model endpoint or **Split by workload** for two. Set the provider, endpoint and exact model name. Saved routes can override launcher defaults. For Ollama, select an installed model and set the endpoint to the port your Ollama server uses. See [model routing](#phase-14--model-routing) for workload choices.

## JSON and recovery

**Keep simulation data out of Git.** Use a private directory outside the checkout for studies, exports and backups. The default `data/` folder is ignored. Git also ignores JSON files throughout this repository because they can contain credentials, conversations, model exchanges and player records. If a new source fixture needs JSON, review it and add a specific exception for that file. Keep startup logs and generated reports private. Check `git status --short` and `git diff --cached --name-only` before committing.

Data lives under data/worlds. The app maps usernames to generated IDs so names cannot become filesystem paths. Each character has separate profile, backstory, personality, rules, knowledge, goals, foundational, memories, relationships and inventory JSON documents. Portrait uploads are stored as data URLs in profile.json. Each user's conversations folder groups JSON transcripts by character. The canonical group transcript is stored once per session. Timestamps use UTC. A pending journal replays interrupted multi-file writes at startup.

Use a single process per data folder. Make external edits only with the app stopped. Preserve IDs and shapes. For a consistent backup stop the container, then copy the entire data directory, including config, pending journal if present, and worlds. Keep backups private. Restore into an empty folder and start with STUDIO_DATA pointing to the restored copy. Startup also restores the saved admin password hash.

## Player accounts

Select a world before signing in. **Register a new player** submits a request to **Admin → Users** in that world. Approval creates the playable profile. Declining releases the name. Existing characters retain their IDs and data and require an administrator to issue an initial password if they have none. Credentials are stored as salted hashes in config/players.json, outside the world and model inputs. Back up config and worlds together.

Use **Change password** in the player menu with the current password. If lost, contact an administrator. Verify the player's identity before selecting **Issue one-time password** in Users. Deliver the displayed password privately. This replaces the previous password and revokes existing sessions. The one-time password lasts 30 real minutes. On first use it grants only 10 minutes to set a different password. If interrupted, request another. Use HTTPS on untrusted networks and never reuse a password over plain HTTP.

## Chat API

Choose a world from GET /api/v1/worlds. Relative to its URL, POST /account/register with username and password, then wait for approval. POST /account/login using the same fields. If reset is true, POST /account/reset with username and a new password before playing. POST /account/change also requires current_password. Keep the updated cookie after each password change. POST /account/logout with an empty JSON object to sign out. Player sessions expire after 12 real hours or on restart. The old username-only /users route is retired.

Example for an approved Robin account using Bash, curl and jq. Use the same username throughout. Usernames are case insensitive.

```bash
base=http://127.0.0.1:8780/api/v1/worlds/default
jar=$(mktemp)
trap 'rm -f "$jar"' EXIT
read -rs -p "Player password: " pass
printf '%s' "$pass" | jq -Rs '{username:"Robin",password:.}' | curl -fsS -c "$jar" --json @- "$base/account/login"
unset pass
npc=$(curl -fsS -b "$jar" "$base/state?username=Robin" | jq -r '[.npcs[] | select(.busy == false)][0].id')
session=$(curl -fsS -b "$jar" --json "{\"username\":\"Robin\",\"npcs\":[\"$npc\"]}" "$base/sessions" | jq -r .id)
curl -fsS -b "$jar" --json '{"username":"Robin","speech":"Who keeps the lighthouse?","action":"Unfolds a map."}' "$base/sessions/$session/messages"
curl -fsS -b "$jar" "$base/sessions/$session/messages?username=Robin"
```

Repeat the final GET while busy is true. The partial field contains provisional speech. Only messages in the transcript have been committed. Reconnect in the browser as Robin or use `GET /state?username=Robin` to see session IDs. Use `POST /sessions/{id}/end` with the username to release participants. See [example.py](example.py) for a complete Python client using the standard library.

Send an offer via `POST /sessions/{id}/trade` with username, a unique request_id, operation set to offer, target participant ID and give and want maps of object IDs to positive quantities. For gifts leave want empty. Accept and reject require the incoming offer_id instead of terms. A counter includes offer_id and new terms. Reuse the same request_id only when retrying the same operation. In chat, trust the structured offer status and actual inventory even if a character's words differ.

## Verification

Use Python 3.13 with requirements.txt and pytest installed. Run `python3 -m pytest -q`. Tests use disposable worlds and offline provider streams. The application stores all memories, but sends a bounded recent selection to the model to fit local context limits. The private recall checkbox limits acquired memories and model-developed relationships and goals to the same group. It cannot retract what a participant has already seen.

## Locations, environments and the world narrator

In **Administration → World**, add a public description, optional environmental details and a time zone. Add locations with names, descriptions and surroundings. Each location and event is added to a draft. Choose **Save world** to publish it. End open conversations at a location before deleting it. Existing worlds start with no locations or events. Sessions without a location continue normally.

Events describe what is happening during a time window. They can apply everywhere or to a specific location. Enter a date for a single occurrence or leave it empty to repeat daily. Start times use the world time zone (Europe/Copenhagen by default). Duration is elapsed minutes, up to a week. On a clock change, a repeated local time starts once at its first occurrence. A skipped time shifts forward by the size of the gap. Overlapping events appear together. They change the scene available to the model without forcing character actions or altering inventory.

Players move through the world before starting a conversation. **Scene details** shows the current environment and events. NPCs receive the world description, their current surroundings and applicable active events. The entire group shares one clock reading per round.

**Ask world narrator** starts a separate conversation with no NPC reservation. The narrator receives the world's shared lore, rules, locations, current events and its own recent conversation with that user. It cannot trade, change NPC state or look up private conversations. Its transcript is saved with the user's history and can be inspected by admins. Keep world content concise enough for your model's context window and keep secrets out of public descriptions.

For the API, read the current scene and location IDs from GET /state. Character chats use the current location. The narrator can also answer questions about an explicitly requested location. To ask the narrator, POST the following body to /sessions and use the returned session ID with the ordinary messages endpoint.

```json
{"username":"Robin","narrator":true}
```

World settings use POST /admin/world with description, environment, timezone, locations and events. Arrays replace the existing list when supplied. Each location has id, name, description and environment. Each event has id, name, description, location, date, time and minutes. Use empty strings for global location and daily date. IDs may be omitted on new entries and must be retained for later edits.

## Exploring a shared world

Everyone starts at the world root. Create an inn under the world in **World → Locations**. Later you can add a bedroom and choose the inn as its parent. Each step enters a child or returns to the parent. Size and distance are optional descriptions, not travel delays. Characters learn about their immediate place and enclosing environment. Only occupants of the same room can interact directly.

Under **Characters** choose an NPC's starting location and add appointments. A blank date repeats daily. A mandatory appointment moves the NPC at the start of the active window and prevents voluntary movement during it. A flexible entry is given to the model as an intention. If mandatory appointments overlap, the most recently started takes precedence. Entering a different location ends private local conversations. The narrator remains available.

### Ships and wagons

Set the vehicle type on a location. Its parent is the departure stop. Add cabins or a deck as ordinary children. In **World → Routes**, choose the vehicle, starting stop, destination and duration in hours or days. An optional local date and time dispatches it once. Admins can dispatch from **Activity**. Enable players or NPCs on the route to allow them to depart from aboard, including before a scheduled departure. A vehicle cannot contain another vehicle.

While underway, passengers can move among rooms aboard. Nobody can cross the boundary, even by administrative placement or a mandatory appointment. The app retries a blocked appointment while its window remains active. All passengers, including disconnected players, arrive with the vehicle. Times use the world clock. A speed of 1 follows real time, including downtime. Changing speed affects future elapsed time. The server catches up scheduled journeys on startup. It does not generate missed conversations while powered off.

### Conversations and autonomy

Public chat is heard by people present in that location. An arriving player sees new messages. Private chat can include nearby players, NPCs or both. Moving away retains witnessed history. Public NPC meetings convened by an administrator can be watched. Trading uses private character sessions. All conversations are visible to admins. Usernames remain the only sign-in credential and are visible to nearby players, so use a trusted network.

An open player client signals presence by polling the world. Presence expires after 45 seconds. With nobody online in a world, the default is one free NPC turn every 180 real seconds. Set this in **World** or use **Activity → Take one turn**. A character can remain still, move, depart, speak publicly or address another free NPC privately. A private approach starts an alternating conversation. Appointments and scheduled journeys run even with background decisions disabled. History and model logs grow with each turn.

### API additions

All paths below are relative to the world API. Use GET /state?username=Robin to refresh presence, inspect local players, NPCs, world.exits and available world.routes. POST /move with username and location, or POST /depart with username and route. An empty location ID is the world root. POST /sessions with username and public set to true to enter the room. For a private group include arrays of other player IDs in players and NPC IDs in npcs. Messages use the original session endpoint.

## Homes, belongings and sleep

1. **Draft characters.** Existing characters retain their inventory and remain released. New characters are drafts. Only released residents appear in conversations, free turns and public rooms.
2. **Home design.** Use Characters → Design home or Homes to pick a public site on land. The resident's model proposes a home and furnishings. Review, edit, regenerate all or part, or reject. Approval publishes the residence, approved new object types and individual furnishings together and releases the character. Existing residents can use this workflow too. Admins edit the finished location in World.
3. **Visits.** Players can accept a model-issued invitation when both people are still together on land. Acceptance moves both people and closes their previous private sessions. The guest can explore subrooms. Leaving ends permission. A host leaving, resting, sleeping or dismissing a guest ends the visit. The narrator has no access to interiors or their events. Home names are public.
4. **Physical objects.** Use Objects for world-wide definitions and Items to place individual copies at a location, in a person's inventory or in a container. NPCs can suggest an additional type during a turn. Items lists these suggestions for approval or rejection. Approval alone never gives someone a copy.
5. **Discovery and storage.** Visible objects can be inspected. Hidden ones require a search by each person. Private objects require ownership. Closed containers conceal their contents. Containers can be nested with no weight or slot limit. Ownership prevents theft and containment cycles are prohibited. Trade stacks normally. Plain portable units can become individual objects and convert back when no writing, contents or special properties would be lost. Gift individual tradeable objects directly when empty of other items. Unique objects cannot be stacked.
6. **Written records.** Read and append entries with author and timestamp. Text stays with the item and persists independently of the author's memory. Reading is private. A model receives the observation on its next eligible turn. To fit local model context, large object menus rotate across turns. Players see the full menu.
7. **Fatigue.** Only NPCs gain fatigue. The default is five points per world hour and full recovery in eight hours. A model can rest for an hour, finish resting early, or plan a sleep duration. At 100 fatigue the body requires sleep. Sleep takes precedence over appointments. A comfortable bed improves recovery. Existing residents without approved homes are unavailable during sleep in their current location.
8. **Travel.** A resident in transit sleeps in an accessible assigned berth or stays aboard. If still asleep at arrival, they return home. Only designated crew can receive a wake request from someone in the same location while underway. The crew member decides how to respond. No disturbance at home.
9. **Memory.** Permanent memories are administrator-only. Important notes have five slots per person, with the original audience retained through edits. After four hours asleep the model may review a bounded selection from one audience, retain, rewrite or forget experiences, update notes or forget a learned relationship. Inactivity at 30, 90 and 180 days is guidance. Nothing expires solely because of age. Former versions are archived. Chats and model logs remain available. No dreaming or player fatigue.
10. **Inspection.** See Characters → Condition for fatigue and sleep history. Model logs include home designs and sleep reviews. Each world has items.json, and NPC folders have separate permanent.json, important.json, archive.json, sleep_history.json and proposal.json files. Configure a backup of the whole data directory, including private records.

### Additional API operations

Use the existing world prefix and administrator cookie. POST /admin/npcs creates a draft or updates a character. POST /admin/propose accepts id, parent and optionally part (items or description). POST /admin/approve accepts id and the reviewed proposal. POST /admin/reject takes id. POST /admin/items takes type, holder (place:ID, person:ID or item:ID), optional owner, title, visibility and text. POST /admin/approve-item and /admin/reject-item take the resident id and proposal_id. Approval can override definition fields. POST /admin/condition accepts id and mode (rest, rise or sleep). POST /admin/reflect requests a review while asleep. For edits to notes from different audiences pass note_sources keyed by person with the original zero-based indices or null for new notes.

GET /state?username=Kai returns items and actions. POST /interact with username and the selected action's fields, adding text for write or append. The server rechecks access at execution. POST /visit takes username and a boolean accept. POST /wake takes username and the crew member's id. This remains a trusted LAN application. Player requests require their session cookie.

## Phase 11 · Activity and controlled observation

Open **Administration → Activity** or visit /admin#activity. Filter events by resident, location (origin or destination), local date range and activity type. Expand a row to compare the requested action, actual outcome and any speech or gesture. **View model exchange** opens the recorded request and response. New activity waits behind a button while you inspect older entries. The timeline starts when this version starts recording. Older transcripts remain separate. Model-generated descriptions do not establish that an object changed hands or that a document was read.

### Greyhaven study

The observation copy uses a separate data directory, port, container and sign-in cookie. Its initial administrator password matches the source at export. Only operator sign-in and sign-out are writable through the web interface. The LAN viewer at /watch is intentionally public on the trusted network. It shows resident names, roles, state, location, fatigue, general activity and elapsed world time. Private transcripts, model output and document contents stay in the administrator interface. Use a private LAN and protect the data folder. The administrator sees controls shared with the regular application, but the observation server rejects edits.

Use an empty destination outside the live storage tree. The exporter expects the three founding residents with approved homes and no other locations. It takes two matching reads of the scenario inputs, and fails if a pending transaction or change is observed. It does not open a writer on the original. It starts fresh sessions and logs, preserves resident memories and user name references, and resets fatigue, sleep history and appointments for the trial. Original records remain in the source. Three new fictional residents and their furnished homes are fixtures for the copy alone.

```bash
umask 077
python3 prepare_trial.py "$PWD/data" "$PWD/../NPC-Studio-Lab/new-week"
podman build -t localhost/npc-studio:study -f Containerfile .
podman run -d --name npc-new-week --network host --userns keep-id \
  --user "$(id -u):$(id -g)" --cap-drop all --security-opt no-new-privileges \
  -v "$PWD/../NPC-Studio-Lab/new-week:/data:Z" \
  -e STUDIO_TRIAL=1 -e STUDIO_HOST=127.0.0.1 -e STUDIO_PORT=8782 \
  -e LLAMA_URL=http://127.0.0.1:18080 localhost/npc-studio:study
python3 study_report.py "$PWD/../NPC-Studio-Lab/new-week"
```

The example listens on loopback. For LAN viewing, change STUDIO_HOST to the computer's LAN address. Keep the report private. It includes a list of gestures for manual review. Text matching flags candidates and can miss paraphrases or match harmless references. The counts for object interactions use the committed structured actions. A choice listed in a prompt counts as an opportunity, even when the NPC chooses a different action. Each decision can have multiple effects. Updating a goal or relationship means the model supplied an accepted value. It may be the same as the previous value.

The study starts at 06:00 local time on the next world date. Town Square is the world root. The Swift connects the Harbour and Gull Island. Scheduled passages are independent of passenger decisions. Every half hour, all due residents get opportunities in groups of up to three, prioritized by longest wait with one initiator per location per group. Earlier studies retain their two- or four-hour schedules. This leaves other residents available for a private reply. All voluntary actions and replies use llama.cpp with live-qwen35. The world clock waits for inference, advances in half-hour increments for new observations, and checks exhaustion, travel, recovery and reflection. The app persists the timeline with the world state and stops advancing after 168 elapsed hours. Restarting a completed trial keeps the result available. Interrupting a running trial can skip unfinished turns in the current batch. Failed requests stay in the logs without invented replacement choices.

The experiment is a sampled observation. The model is stochastic and each resident can have a different number of opportunities. Use the results to identify questions for further testing.

## Phase 11.5

Free turns show who can hear speech, recent physical results, fatigue and estimated recovery. The model picks an action before narrating it. Narration alone cannot change an object or establish a fact.

After the action is recorded, a separate private model call can select up to two distinct pieces of evidence or none. The engine supplies the recorded result, speech the resident heard and any text actually read. It labels reported information separately from observations. The model may also record an unverified belief. A failed selection leaves the action intact and adds no fallback memory. Admin Activity links the memory decision to its model exchange. Sleep reviews specify edits explicitly and retain unchanged memories and their sources.

The shorter interval gives residents more opportunities to rest or act. Compare choices per opportunity across trials and report the interval alongside the model. A change in the totals alone cannot identify the effect of a prompt change.

## Phase 12

The live world uses a per-resident idle timer. Change the interval in world settings in world minutes (default 30). The legacy real-time interval remains in old world files for compatibility. Pausing the world clock prevents new automatic turns. A resident who is asleep, resting or busy cannot initiate an idle turn. Idle residents can act even while a player is connected. Each model can stay silent and choose Stay. A missed opportunity never produces a scripted replacement action.

Autonomous decisions and private replies select an intent first. The simulator resolves it before asking the model for visible narration alongside the private memory decision. Speech is still spoken before the result. A failed second call leaves the committed action intact. Inspect and Read have different effects. Only a read can return written content. Treat generated narration as roleplay, even after a successful operation.

Each resident sees current fatigue, approximate minutes until exhaustion, the cost of another half hour awake and recovery estimates. Physiology still enforces exhaustion. No fatigue threshold chooses voluntary sleep or changes the model's selected action.

## Spontaneous private conversations

After one resident approaches another, speakers alternate while both stay present, awake and engaged. Each new speaker sees the preceding dialogue and independently decides what to do. Movement, sleep, rest or a decision to leave can end the exchange. Spontaneous conversations have no turn limit. In half-hour trials each participant can speak once per half-hour, with both reserved for the same conversation across clock ticks and server restarts. A failed trial reply leaves the turn with that speaker for the next opportunity. The observation can finish with conversations still open. Outside trials, spontaneous speakers alternate continuously.

Admin Activity groups the full private exchange under each related event, including replies recorded as movement or object actions. Filters select events. Expanding one shows the surrounding conversation even when the other speaker is filtered out. Historical conversations are grouped from the existing timeline without rewriting them. The public observer omits dialogue.

## Model exchange statistics

Model logs and Activity show measurements only to authenticated administrators. Elapsed time uses a monotonic clock from request setup to stream close, including wait time. First model text is the first nonempty generated content fragment. Provider time is the sum of llama.cpp prompt and generation times or the total reported by Ollama. These durations use real time even when the world clock is paused.

Byte counts distinguish the serialized request body, the UTF-8 response text stored in the exchange and the downloaded HTTP body including streaming frames. A stream stopped early counts only the bytes received. Headers are excluded. Prompt processing and cached tokens use provider counters. Unavailable measurements are omitted in the API. Historical summaries use saved provider counters and an estimated request size, without rewriting the original logs.

## Joining a live experiment

Trials default to read-only. Add STUDIO_TRIAL_PLAY=1 alongside STUDIO_TRIAL=1 to enable /play on that copy. The observer remains at /watch. Use only on a trusted LAN. Players need an approved account in the observation copy. Admin credentials still protect model logs and other administrator operations remain read-only apart from player account administration, model routing, additive grants, item placements and quest administration in opt-in play trials.

The timeline marks the first player sign-in and the first player message separately. While players are present, there is a ten-second window between batches for starting conversations. The world clock waits for active player responses. Disconnected private groups release their characters after two real minutes offline, checked at batch boundaries. New player writes stop at the end of the observation.

## Giving items to players

In Users, choose Give item on a player card. Select a portable non-unique type or enter a new name and optional description. New types are portable and tradable. The quantity is added to the existing inventory. Each grant creates a dated admin Activity entry with the recipient, quantity and resulting balance. Repeating the same request ID returns the existing receipt. A new form creates a new grant.

During an opt-in player trial administrators may also place objects and manage quests. It is unavailable on observation-only copies and after the clock stops.

## Phase 13 · Quest journals

Use **Admin → Quests** to assign work to NPCs or offer it to players, inspect steps and history, or spot missing references and supply shortages. Use **My quests** in the player menu to offer work to someone present, accept, decline or abandon. Names remain username-based identities. Quest steps may specify a catalogue type or an individual copy. A unique type requires a placement at creation and cannot be consumed, stacked or converted back.

Each step waits for the preceding one. Visiting means reaching the exact location. Meeting needs both parties present. Messages require exact spoken text in the recipient’s audience. Delivery requires a committed gift, net transfer on accepted trade, or placement at the specified destination. A promise, a pending offer and a rejected trade give no credit. Loss of required inventory reopens the acquisition step. The journal and actor changes are committed together. An NPC receives verified progress and decides how to respond. Offline users, inaccessible items and character choices can leave quests unfinished. A warning identifies missing references or insufficient world supply, without promising an accessible path.

The world API exposes quests and quest_options in player and admin state. POST JSON to /api/v1/worlds/default/admin/quests with the admin cookie. Player offers use /api/v1/worlds/default/quests plus username. POST username to /api/v1/worlds/default/quests/{id}/accept, /decline or /abandon. Replace the example IDs with choices from the same world.

```json
{"title":"Bring ink to Mira","assignee":"rowan-id","steps":[
  {"kind":"obtain","item":"ink-type","quantity":1},
  {"kind":"meet","target":"mira-id"},
  {"kind":"deliver","item":"ink-type","target":"mira-id","quantity":1}
]}
```

Other steps include visit with a location ID and message with a character ID and message. A location delivery target starts with place: followed by the location ID. Empty location IDs represent the town square. NPCs may propose steps in private conversation. Only authorized participants see their journal, while administrators can inspect all quests.

For the isolated three-day study, run `python3 prepare_trial.py data /path/to/unused-folder --quests`. This replaces the ordinary seven-day fixture with 72 hours and three administrator assignments in the export only. Rowan starts with ink, the brass seal is in the library and Perrin has an exact message for Nessa. Residents decide how to act, including whether to abandon the assignment. Launch with the existing trial instructions using the new data directory.

### Quest reply window

When an NPC submits a structured offer in a chat, voluntary departure waits up to 90 real seconds for the recipient to accept or decline. Each offer has its own clock. Saying something that sounds like a quest does not open a window. An unanswered offer stays in the journal. If the NPC intended to stay, timeout does not make them leave. Players may end the conversation at any point. Only administrator-staged sessions retain their configured round limit. During a player trial the world waits for pending player replies within this window.

### Administrator assignments and history

Choose a character’s name or **Action history** on the Characters tab to open Activity filtered to their records. Events include decisions, speech, outcomes, errors, related model calls and older pages. Use **Quest status** on the Quests tab to distinguish Assigned and Accepted, which are both active, from Offered, Declined, Abandoned and Resolved. **Reuse quest** copies the title and conditions into an editable draft with no recipients, progress or history.

The admin endpoint accepts one assignee or a list of distinct character IDs in `assignees`. A list creates a batch with a separate quest per recipient. All entries validate before any are saved. The single form returns one quest and the list form returns an array. Administrator assignments to NPCs take effect immediately. Players and recipients of non-admin offers choose whether to accept. Older offers retain their original status. Assignment gives no instruction on how to act and grants no items. A character can still abandon work. Acquired individual objects appear separately from visible nearby objects in model requests.

For earlier administrator offers to NPCs, **Reoffer** applies the assignment rule to the original quest. It preserves the ID and history, records the admin action and checks current requirements. It cannot change a player offer, a peer offer or a quest that has already received a response. POST the existing quest ID as `{"id":"quest-id"}` to the authenticated admin/reoffer endpoint.

### Placing quantities

In Items → Place item, choose a type, quantity and destination. Use Unowned and Visible for accessible supplies. Each placed copy gets an independent ID. In My inventory, enter a quantity next to a supply and choose Place here. Player deposits preserve ownership. The admin/items and interact deposit endpoints accept an integer quantity from 1 to 1000 per operation, defaulting to one. Unique objects remain singletons. Multi-item placement is atomic. The response includes all copy IDs and a quantity, and retains the first item ID for older clients. Phase 13 play-enabled trials record admin placements on the timeline.

In My inventory and Trade or give, ordinary loose copies count together with supplies. Expand Inspect individual copies for individual actions. Unique, titled, concealed, written, writable, and container objects stay separate, as do contents inside a container. Offers leave ownership unchanged until accepted. Acceptance rechecks both parties, transfers net amounts using supplies first, and preserves each physical copy and its ID. The player state exposes combined counts in stock and the player's grouped IDs in stack_ids.

## Phase 14 · Model routing

In [Admin settings](/admin#settings), choose **Model routing**. This configuration applies to all worlds in this instance. New rounds use the saved configuration. In-flight rounds keep their original settings through memory generation.

- **Single server** sends every workload to Primary, including memory and narration. It ignores NPC overrides and never retries on Secondary. To free the other GPU, stop its external model server separately after outstanding calls finish.
- **Split by workload** lets you assign autonomous turns, autonomous memories, player chats, chat memories, narration, sleep reflection and home authoring independently. Each server can use its own llama.cpp or Ollama model. Use a trusted base URL reachable from the app, such as `http://127.0.0.1:18080` on host networking, and the model name or alias. The model servers control GPU selection. NPC overrides are inactive here too.
- **App defaults and NPC overrides** keeps the original provider behavior with LLAMA_URL and OLLAMA_URL. Existing installations start in this mode.

Optional fallback in split mode retries eligible availability failures once on the other server before output begins. Enable it only if both servers may receive those prompts. No scripted NPC choice replaces a failed model call. [Model logs](/admin#logs) show backend statistics and individual attempts, including failed attempts. Older records retain their original metadata.

## Live character overview

Admin → Characters refreshes activity about every two seconds while the page is visible and no dialog is open. Pick one or more names to follow, or choose **All characters**. The browser remembers selections separately for each world. The status shows current work or rest. The last action and its in-world timestamp come from the activity history, with failed attempts marked separately. Select a character name for the full history.

## Daylight and sleep patterns

**Admin → Characters → Daylight** configures the selected world's local sunrise, sunset and twilight in whole minutes per transition. The preview shows a regular 24-hour day. Sunrise defaults to 06:00 and sunset to 18:00. Dawn is the hour before sunrise and dusk is the hour after sunset by default. Daylight can span midnight. At clock changes the first occurrence of a repeated time applies, and a skipped time takes effect at the first valid minute. The world clock drives the sky in chat, the observer and model prompts.

Choose **Rhythm** on a character card. Existing residents start with flexible timing. Early bird and Night owl are preferences. Use the personal note to specify habits. Awake hours measure the time from full energy to exhaustion. Sleep hours measure recovery time from exhaustion before comfort bonuses.

- **Nocturnal** permits wakefulness from sunset to sunrise, including dusk and dawn. **Daylight only** permits the inverse. The body requires sleep at the boundary. The next eligible transition offers a model decision.
- **Extended cycle** starts a fresh active interval when applied to an awake resident. Try the 72/16 preset. Short rests count toward the 72 hours. After that the body requires at least 16 hours of sleep. The model may decide to sleep longer. Changing the active duration starts a new interval. Editing a preference alone leaves the timer intact.
- A voluntary sleep choice includes an intended duration and reason. Upcoming or active appointments, full recovery, the planned time, sunrise, sunset and authorized crew requests can prompt a private wake check. A successful response chooses whether to get up or sleep longer. An invalid or unavailable response leaves the resident asleep and eligible for retry after five world minutes. Checks use the autonomous model route. The existing reflection route handles optional memory reviews separately. Administrators can inspect **Condition**, Activity and Model logs.

Settings apply to the selected world and persist through restarts. Completed observation clocks stay stopped. A saved change does not start a new experiment. The admin API accepts POST /admin/daylight with sunrise, sunset and twilight, and POST /admin/rhythm with id, kind, awake_hours, sleep_hours and preference. Valid kinds are flexible, morning, evening, nocturnal, daylight and cycle. Both spans use half-hour steps. Awake hours range from 1 to 240 and sleep hours from 1 to 168.

### Characters without sleep

Check **Does not require sleep** on a new character, or choose **No sleep** under an existing character’s **Rhythm**. Applying it ends any current sleep or rest and records the change. These characters remain awake without fatigue or sleep checks. Changing the rhythm again restores ordinary sleep behaviour.

### Quest rewards and admin decisions

- **Admin → Quests** supports an optional reward per recipient. Select a portable, non-unique item type and quantity. The system creates those items on completion, either directly in the recipient’s inventory, at a pickup location, or with a designated NPC. NPCs decide when to collect or hand over rewards.
- **My quests → Offer quest** lets players pledge their own tradeable stock or a specific carried item, including a unique object. Empty containers before pledging them. The giver keeps the reserved items until handoff. They cannot be used, sold or promised twice. Supply units become carried copies when reserved. Declining, abandoning, replacing or waiving the reward releases the copies back to the giver.
- When both characters are present at the same location, the player who offered the reward chooses **Hand over reward** in **My quests**. For location rewards the recipient chooses **Collect reward** there. NPC offers and handoffs require a model choice. Saying a reward has been given does not transfer it.
- Administrators can edit rewards on open quests, **Mark done** or **Cancel quest**. Closing offers the original reward if still reserved or available, no payment, or a replacement. Verified steps and history remain intact. Closed quests cannot pay twice. Completed trials keep their clock stopped and do not accept new player turns.
- The player quest API accepts an optional reward such as `{"type":"<owned option id>","quantity":2}` from `quest_options.reward_types`. Use the usual authenticated quest action POST with `handoff` or `claim`. Admin rewards add `via` set to `system`, `person:<npc id>` or `place:<location id>`. Admin POST `admin/resolve` accepts `id`, `expected` (current status), `history_length`, `action` (reward, complete, cancel), `payment` (original, none, replacement) and a reward for edits or replacements.

## Phase 18 · Bellwater investigations

Prepare a new seven-day observation using the original, unused three-day Bellwater seed. The destination must be new. The builder copies the admin authentication and model routes, so keep the folder private.

```sh
umask 077
python3 prepare_bellwater.py /path/to/bellwater-01/seed /path/to/new-week/seed
cp -a /path/to/new-week/seed /path/to/new-week/run
```

Mount only the run copy as the trial data folder, with STUDIO_TRIAL=1 and STUDIO_TRIAL_PLAY=1. Use the existing Bellwater watch page branding. The 168-hour controlled clock stops after day seven.

The catalogue contains ten initial quests and sixty commission definitions. Thirty-six definitions require the same assignee to visit two distinct cities in order. A teammate or delegate cannot provide those visits. Each accepted assignment has a separate journal, so the journal count differs from the catalogue count. Administrator work opens on schedule with space for three concurrent open assignments per recipient at dispatch. NPCs choose whether to approach eligible recipients in private conversation. A required duty is visible to the model and does not cause an automatic offer.

- **Quests → Commissions** shows offer windows in world hours, chain dependencies, missing resources, available work and recipients. Filter Travel for the cross-city catalogue. Expiration closes recruitment. Accepted work continues. First-to-accept closes other offers. Individual assignments need all slots completed for a dependent commission to open. Shared progress starts once the entire team has accepted. Each member receives their own reward.
- **Quests → Knowledge** shows original witnesses, current holders, conflicting accounts and beliefs. **Provenance** traces disclosures. Only an explicit share transfers a claim. A relay retains the original witnesses. Two tellings from one witness do not count as independent confirmation. Learning a claim does not imply believing it.
- **My quests → My knowledge** lets a player inspect known claims and interact in a private conversation. A character can offer a nearby helper an eligible current step. The helper chooses whether to accept. Subtasks are unpaid, cannot be delegated again and never duplicate the parent reward. Already verified discoveries and introductions can satisfy later requests for the same evidence.
- The system records eligibility and evidence. The model chooses all NPC social actions, including disclosures, belief changes, offers, responses and handoffs. Speech alone cannot unlock an information-dependent objective.

## Phase 19 — Documents, discoveries and the lost crossing

In **Admin → Quests**, use **+ New knowledge**. A claim can have eyewitnesses, people initially told by those witnesses, or no holders at all. Importance is an admin label. Give incompatible accounts the same conflict group. Use **Edit knowledge** for a correction that should reach everyone who knows the claim. Create a separate claim for different testimony. Archiving retains evidence and copies, prevents new sharing and discovery, and is blocked for live dependencies. Restoring reactivates existing links.

1. Place an instance under Items. Choose a writable type for a letter or book, or a non-consumable fixture for an environmental clue. Object type names are public. Put secrets in the attached account or the written contents.
2. For optional work select **+ New commission → Discovery**. Configure eligibility, distribution and deadline. To attach knowledge alone, skip this step.
3. In **Object discoveries**, choose the exact copy, then **Read** or **Examine**. Select all accounts and offers to retain for that action. Empty selections remove its links. Each separately linked original is an independent source. Copies written by characters instead retain their actual sources.
4. Players choose an object in Around me or Inventory. Searching or taking a document does not reveal the account. Reading or examining can unlock an offer in My quests, subject to eligibility at that moment. Reading again can reveal newly available work but cannot duplicate or reopen an offer. NPCs use their own model choices.
5. **Record in document** transcribes a known account. Free writing can contain rumours or lies and receives no verified attribution. Old physical copies keep their text after a correction. Only a current copy can teach or publish the revised claim. **Provenance** traces the document, actor and original sources.
6. Objectives support locating an accessible copy, reading, examining, documenting, delivering a nonblank document, and publishing a recorded account at a specified location. Publishing happens when the writer records it on a visible document at the location or places their visible document there. Learn and Confirm accept verified sources, including document evidence. Two copies of one account from the same source count once.

Use `python3 prepare_bellwater.py --archive ORIGINAL_SEED NEW_SEED` to prepare an independent 168-hour experiment from the unused three-day Bellwater seed. Copy NEW_SEED to a separate run folder before launching. The original 70 designs are joined by six discovery opportunities, giving 40 intercity designs out of 76, with 107 claims and four mysteries. In **Commissions**, filter by **Night ferry**. The principal investigation depends on hidden writing, travel and witness information. Neither discovery nor success is guaranteed.

## Admin map and movement history

Open **Map** or **/admin#map**. Filter by character, player, vehicle, object, supply, name or location. Select a subject under **Follow** or tap a position to inspect its trail. Select a ship or wagon to inspect current passengers, nested cargo and journey times. A gold marker indicates progress based on world time along a schematic route. Times in the history filters use the world's local clock. The current positions stay live while viewing earlier records.

The admin-only history begins with a baseline on upgrade. Earlier successful NPC changes of location come from the activity timeline, and earlier vehicle journeys come from saved departures and arrivals. Historical ownership, occupancy and other missing observations are left unknown. New moves include nested possessions and their carriers, embarkation, departure, arrival, disembarkation, and transfers within a location. Supplies without individual IDs are tracked by type and quantity per holder. World state and movement pages commit together. The public watch and player APIs do not expose this ledger.

### Replaying movement

Use **Add to selection** repeatedly to follow a mix of characters, vehicles and specific objects. Tap a numbered chip to remove it. Select a city on the world map to open its buildings, homes and docked vehicles. **All locations** returns to the world view.

Choose **From** and **Through** in world time. Use **Play**, **Pause** or the time slider to inspect positions and journeys. **Return to live** keeps the selection. Replay is local to the administrator’s browser and never changes the running world. Before full tracking began, the map combines earlier NPC positions with recorded vehicle journeys and the current layout of buildings. Missing object and player positions stay unavailable.


## Running the Phase 21 Bellwater study

This optional seven-day study adds work schedules and five supporting characters to the ten original residents. The supporting characters can hold clues, objects and commissions. Spontaneous conversations have no turn limit.

**Requires the private, unused three-day Bellwater seed.** A new Greyhaven installation cannot substitute for it. Use the Python environment above for the preparation scripts. Each step writes a new directory. The seed includes admin authentication and saved model routes. Keep all copies private and start the model servers specified in those routes before launching the study.

From the repository root, prepare a new run in a private directory outside the checkout. If you already have a prepared Phase 21 run, skip this block and set `RUN` to its absolute path. Starting an unfinished study advances it.

```bash
set -e
umask 077
read -r -p "Path to unused Bellwater seed: " original
study=$(mktemp -d "$HOME/bellwater.XXXXXXXX")
.venv/bin/python prepare_bellwater.py --archive "${original:?Seed required}" "$study/archive"
.venv/bin/python prepare_shifts.py "$study/archive" "$study/shifts"
.venv/bin/python prepare_dialogue.py "$study/shifts" "$study/seed"
RUN="$study/run"
cp -a "$study/seed" "$RUN"
printf 'Run directory: %s\n' "$RUN"
```

Use the same terminal for the commands below. The regular launcher does not enable trial mode. Mount only the writable run copy.

```bash
podman build -t localhost/npc-studio:study -f Containerfile .
podman run --rm --name npc-bellwater --network host --userns keep-id \
  --user "$(id -u):$(id -g)" --cap-drop all --security-opt no-new-privileges \
  -v "${RUN:?Set RUN to the trial copy}:/data:Z" \
  -e STUDIO_TRIAL=1 -e STUDIO_TRIAL_PLAY=1 -e STUDIO_HOST=127.0.0.1 -e STUDIO_PORT=8784 \
  localhost/npc-studio:study
```

Open [Watch](http://127.0.0.1:8784/watch), [Admin](http://127.0.0.1:8784/admin) or [Play](http://127.0.0.1:8784/play). Player participation changes the experiment. Omit `-e STUDIO_TRIAL_PLAY=1` for observation only. Stop with `podman stop npc-bellwater`. Keep the run directory to preserve the results.
