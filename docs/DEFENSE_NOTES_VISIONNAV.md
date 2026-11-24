# VisionNav — Formal Defense Notes (Detailed)
## Final Year Project: Assistive Navigation System for Visually Impaired Persons

**How to use this file:** Open in Cursor/VS Code → Select all → Copy → Paste into Microsoft Word.  
**Audience:** Group members who need to understand the project from zero and perform well in the defense.

---

# PART A — PROJECT FROM THE BEGINNING

---

## A1. What problem are we solving?

A visually impaired person (VIP) who wants to travel by city bus in Islamabad faces several hard problems at once:

1. **How do I walk safely to the correct bus stop?**  
   They cannot easily read street signs or a normal map app. They need spoken left/right guidance and awareness of nearby people, cars, and buses.

2. **Which bus should I board?**  
   Many feeder buses look similar. The important information is on the **destination board** (route code such as FR-07 and place names such as PIMS). A VIP cannot reliably read that board by sight.

3. **Is this bus going in my direction?**  
   The same route number can appear on buses going opposite ways. Boarding the wrong direction wastes time and is unsafe.

4. **When is the next bus (according to published schedules)?**  
   Official CDA timetables exist, but they are not easy to use without vision. The person still needs a spoken plan: which stop to walk to, which route, and roughly how long to wait.

**VisionNav addresses these problems as an assistive system** (it helps the user; it does not replace human judgment or the bus driver).

---

## A2. What is VisionNav? (Formal definition)

**VisionNav** is a multi-modal assistive navigation system that combines:

- an **Android mobile application** (Flutter) for voice interaction, GPS walking guidance, and camera capture; and  
- a **computer-vision backend** (Python FastAPI, usually in Docker on a laptop) for object detection, depth/distance estimation, and bus-board OCR.

Together, the system can:

1. Accept a spoken or typed destination.  
2. Propose a **CDA-based bus itinerary** (boarding stop, route, exit, scheduled wait).  
3. After the user confirms with **yes**, start **turn-by-turn walking** to the mapped boarding stop.  
4. While the camera is active, **detect obstacles**, estimate **distance in metres**, and **read bus route text**, then speak the results.

**Project tagline:**  
*Walking directions and bus identification, with spoken guidance.*

---

## A3. Who is the user?

- Primary user: a **visually impaired** Android phone user.  
- Interaction style: **voice first**, touch buttons as backup.  
- Environment: outdoor urban travel in **Islamabad**, focused on **CDA / feeder bus** corridors and mapped stops.  
- Safety assumption: the user (or companion) still **confirms boarding side and exit with the driver/staff**.

---

## A4. Goals and non-goals

### Goals (what we set out to build)
- Spoken trip planning using published CDA schedules and mapped stops.  
- GPS + pedestrian routing to the boarding point.  
- Real-time (near real-time) detection of person/car/bus/truck.  
- Metric distance estimates for spoken warnings.  
- Stable bus route/direction reading from camera frames.  
- A deployable demo path (phone + laptop on Wi-Fi / Docker).

### Non-goals (what we do not claim)
- Fully autonomous travel without human confirmation.  
- Live GPS tracking of every bus on the road (no official live developer API integrated).  
- Perfect OCR in all lighting (especially night LED boards).  
- That every CDA route is fully mapped stop-by-stop in OpenStreetMap.

---

## A5. High-level solution idea (why two devices?)

Running YOLO + metric depth + EasyOCR continuously on a mid-range phone is heavy (CPU/GPU, RAM, battery, heat).  

So VisionNav uses a **split architecture**:

| Layer | Device | Responsibility |
|---|---|---|
| Interaction + mobility | Phone | Speech in/out, GPS, compass, maps, trip logic, camera upload |
| Heavy perception | Laptop/server | Detect objects, estimate depth, OCR bus boards |

**Reasoning:** The phone stays responsive for accessibility. The server can host larger models. This is a standard pattern for assistive and robotics demos (edge UI + compute node).

---

# PART B — SYSTEM ARCHITECTURE (DETAILED)

---

## B1. Architecture diagram (explain this verbally)

```
USER (VIP)
   │  speaks / listens
   ▼
┌─────────────────────────────────────────────┐
│              ANDROID APP (Flutter)           │
│  Voice commands (STT)  │  Spoken output (TTS)│
│  Trip planner (CDA)    │  Walking (ORS+GPS)  │
│  Camera JPEG capture   │  Announcement rules │
└─────────────────┬───────────────────────────┘
                  │ HTTP POST /pipeline/frame
                  │ (+ session id, API key in prod)
                  ▼
┌─────────────────────────────────────────────┐
│         BACKEND (FastAPI + Docker)           │
│  YOLOv8n → ByteTrack → Depth Anything V2     │
│  → distance EMA → EasyOCR on bus → JSON out  │
└─────────────────────────────────────────────┘
```

**Verbal explanation for examiners:**  
“The mobile app owns the user experience and navigation. Each camera frame is sent to our vision service. The service returns structured detections. The phone converts those results into prioritized speech. Separately, walking routes are computed on the phone using GPS and OpenRouteService; they do not require the vision server.”

---

## B2. Why this architecture? (formal reasoning)

1. **Accessibility constraint:** VIP interaction must be speech-driven and low-friction. That logic belongs on the phone.  
2. **Compute constraint:** Detection + depth + OCR exceed comfortable on-device budgets for our FYP demo phones.  
3. **Modularity:** Navigation can work even if the camera backend is briefly unavailable; vision can be tested with video replay even without walking.  
4. **Deployability:** Docker makes the backend reproducible on defense day.  
5. **Safety of state:** One active phone session prevents two devices from corrupting the same tracker/OCR history.

---

## B3. Communication model

1. Phone acquires a **session** from the backend.  
2. Phone captures camera frames as **JPEG**.  
3. Phone uploads multipart form data to **`POST /pipeline/frame`**.  
4. Backend runs the full vision pipeline and returns **JSON** (objects, distances, bus route text if stable).  
5. Phone’s **AnnouncementManager** decides what to speak and when.

For local demos, phone and laptop must usually be on the **same Wi-Fi**. The app can **auto-discover** the backend using a UDP beacon and subnet scan when the laptop IP changes (common on university networks).

---

# PART C — TECHNOLOGY BY TECHNOLOGY
## (What it is → What it does in VisionNav → Why we used it → Alternatives → Limits)

This is the most important section for defense. Learn each block.

---

## C1. Flutter (application framework)

### What is Flutter?
Flutter is Google’s UI toolkit for building applications from a single codebase, primarily using the Dart language. It draws its own widgets and talks to platform services through plugins.

### What does it do in VisionNav?
Flutter is the entire Android application: Home, Live Vision (camera), Navigation, Plan-a-bus-trip, Settings, Help, permissions, and voice/TTS integration.

### Why we used Flutter
- Fast development for an FYP timeline.  
- Mature plugins for camera, geolocation, speech recognition, TTS, maps, and permissions.  
- Suitable for building an accessibility-oriented UI quickly (large buttons + voice).  

### Alternatives and why not (primary)
| Alternative | Why not chosen as primary |
|---|---|
| Native Kotlin/Java | Longer UI development; more boilerplate for the same plugins |
| React Native | Possible, but team/stack already centered on Flutter for this project |
| Web-only Progressive Web App | Weaker continuous camera + background GPS behavior for this use case |

### Limitation
Flutter still depends on Android OS services (speech engine, GPS accuracy, permission dialogs).

---

## C2. Dart
### What is it?
The programming language used by Flutter.  
### Role in VisionNav
All app logic (trip planner calls, voice handlers, API client, navigation services) is written in Dart.  
### Why
Required by Flutter; strong async support (`Future`/`Stream`) fits network + speech + GPS.

---

## C3. Speech-to-Text (`speech_to_text` plugin)

### What is speech recognition?
Speech-to-text (STT) converts the user’s spoken words into text strings the software can interpret as commands or destinations.

### What does it do in VisionNav?
- Listens for global commands (“plan a bus trip”, “open camera”, “voice help”).  
- Captures destination names.  
- After a trip offer, captures **yes/no** confirmation.  
- Uses English locale `en_US`.  
- Typical listen window is about **15 seconds** (with a long pause allowance), then rearms while the app is in the foreground.

### Why we used on-device/OS STT via plugin
- No separate cloud NLU account required for basic commands.  
- Low enough latency for command-and-control.  
- Fits accessibility: user speaks, app acts.

### Alternatives
| Alternative | Comparison |
|---|---|
| Google Dialogflow / custom NLU cloud | Stronger language understanding, but extra cost, network dependency, and integration complexity for simple command phrases |
| Always-on wake word (“Hey VisionNav”) | Better hands-free start, but harder on Android (battery, OS restrictions); we are **not** an always-on wake-word engine |
| Only touch UI | Not acceptable for VIP-first design |

### Important design reasoning (yes/no)
After TTS finishes speaking a long itinerary, Android audio focus can briefly block recognition. VisionNav therefore uses a **dedicated yes/no listening mode** after a trip offer, so “yes” starts navigation like the on-screen button instead of being typed into the Destination field.

### Limits
Noise, accent, and OS recognizer errors; recognition pauses while the app itself is speaking.

---

## C4. Text-to-Speech (`flutter_tts`)

### What is TTS?
Text-to-speech converts text into spoken audio.

### What does it do in VisionNav?
Speaks:
- trip offers and schedule waits,  
- turn instructions,  
- obstacle distances,  
- bus route confirmations,  
- errors and help.

### Why
VIP users rely on audio as the primary output channel. Visual-only UI is insufficient.

### Alternatives
Pre-recorded audio clips (inflexible); cloud TTS (latency/cost). On-device Android TTS is the practical choice.

### Limits
TTS and STT compete for the microphone/audio path; the app must stop listening while speaking, then re-open the mic.

---

## C5. Android permissions + camera plugin

### What
The app requests **microphone**, **camera**, and **location** permissions and uses the `camera` plugin to capture preview frames as JPEGs for upload.

### Why JPEG upload?
JPEG is compact enough for Wi-Fi upload at interactive rates, and OpenCV/PIL on the server decode it easily. Raw frames would be too large.

### Limits
Upload rate depends on Wi-Fi quality; old frames (> ~3 seconds while walking) are discarded so the user is not warned about stale scenes.

---

## C6. Geolocator (GPS) and Compass

### What is GPS in this project?
The phone’s location services provide latitude/longitude used to:
- choose a nearby boarding stop,  
- compute walking routes,  
- track progress along the route.

### What is the compass used for?
At the bus stop, an **approach-facing coach** tells the user which way to face so the bus approaches the camera (travel direction + 180°). The user can say **check direction**.

### Why
Without GPS, “walk to mapped stop” cannot work. Without heading, the camera may point the wrong way and miss the bus board.

### Limits
GPS error in urban canyons; compass drift near large metal (buses). Always allow human confirmation.

---

## C7. flutter_map (map display)

### What
Displays map tiles and route geometry during navigation.

### Why
Gives a visual aid for examiners/demo and for low-vision users who still benefit from high-contrast map context. Tile data comes from the OpenStreetMap ecosystem.

### Alternative
Google Maps SDK (excellent, but API billing and key restrictions are heavier for academic demos).

---

## C8. OpenRouteService (ORS) — pedestrian routing

### What is ORS?
OpenRouteService is a routing engine/API (HeiGIT) built largely on OpenStreetMap data. VisionNav uses the **`foot-walking`** profile.

### What does it do in VisionNav?
Given origin (GPS) and destination (boarding stop / kerb estimate), ORS returns:
- route geometry,  
- distance and duration,  
- turn-by-turn steps  
which the app speaks and displays.

### Why ORS instead of Google Directions API?

| Criterion | OpenRouteService | Google Directions |
|---|---|---|
| Academic/demo setup | API key in Settings; research-friendly | Requires Google Cloud billing account |
| Map data family | OSM (same family as Nominatim) | Google graph |
| Pedestrian profile | Explicit foot-walking | Excellent walking, but commercial terms |
| Our project fit | Matches OSM gazetteer/stops workflow | Possible, but heavier dependency |

**Formal reasoning:** For an Islamabad FYP demo, ORS provides pedestrian routes with acceptable setup cost and aligns with OSM-based geocoding/stop data. Walking quality depends on OSM completeness in the area.

### Hard requirement
Without a valid **ORS API key**, walking route generation fails even if trip planning text works.

---

## C9. Nominatim (geocoding) + Transit Gazetteer

### What is geocoding?
Converting a place name (“Faizabad”) into coordinates.

### What is Nominatim?
A free OpenStreetMap geocoder. No commercial key, but rate-limited (about one request per second) and requires a proper User-Agent.

### What is the Transit Gazetteer?
A **local** list of transit stop names and coordinates (`transit_stops.json`) so spoken names like “PIMS bus stand” resolve correctly even when public OSM naming is inconsistent.

### Why both?
Nominatim alone is not reliable for every CDA stop phrasing. The gazetteer specializes the system for Islamabad transit language.

### Why not Google Places?
Cost/quotas and weaker alignment with our OSM stop pipeline; gazetteer gives us deterministic academic control over stop matching.

---

## C10. CDA transit data and Direct Bus Planner

### What is CDA in this project?
Capital Development Authority Islamabad transit information (transit map / schedule sources) used to build offline assets such as `direct_bus_routes.json` (on the order of **22 catalog routes** in the project documentation).

### What does DirectBusPlanner do?
1. Interprets the user’s destination.  
2. Checks whether a usable mapped route/stop exists.  
3. Builds candidate **journeys** at the current Islamabad time (including transfers where supported).  
4. Selects a sensible boarding stop (prefer nearer valid stop; verify walking when needed).  
5. Speaks a concise offer: route, toward, board, alight, walk, next bus time.  
6. Waits for **yes/no**.

### Why schedule-based planning (not live bus GPS)?
The public CDA consumer apps may show live-ish information, but the project did **not** integrate an official live developer feed. Therefore VisionNav honestly uses **published timetable knowledge**.

### After-hours behavior
If a destination is served but no journey remains for the rest of the service day, the app explains that published service has ended (typically described around **6 AM–10 PM** style service windows in user messaging).

### Limits (must say in viva)
- Not live ETAs.  
- Some routes are terminals-only or partially mapped.  
- Source conflicts in PDFs/index are preserved carefully rather than inventing stops.

---

## C11. FastAPI (backend web framework)

### What is FastAPI?
A modern Python web framework for building APIs quickly with automatic validation and OpenAPI docs, typically run with **Uvicorn** (ASGI server).

### What does it do in VisionNav?
Exposes endpoints such as:
- health/ready checks,  
- session acquire,  
- **`/pipeline/frame`** for vision processing,  
- related calibration/debug endpoints in development.

### Why FastAPI vs Flask or Django?
| Framework | Fit |
|---|---|
| **FastAPI** | Ideal for ML microservice endpoints; async-friendly; minimal boilerplate |
| Flask | Fine for small APIs, but less built-in typing/validation ergonomics |
| Django | Excellent full web apps; heavier than needed for a pure inference API |

### Why one Uvicorn worker?
Detection trackers, OCR state, and session memory live in process. Multiple workers would duplicate large models and break continuous tracking identity.

---

## C12. Docker and Docker Compose

### What is Docker?
A container platform that packages application code + dependencies into a reproducible image.

### What does it do in VisionNav?
Runs the Python backend with required libraries and model weights in a known environment, with a health check on `/ready`.

### Why Docker?
Defense-day reliability: same backend behavior across machines; fewer “works on my laptop” dependency failures.

### Production note
In stricter deployments, the API is intended behind HTTPS and an API key; cleartext camera streaming over the public internet is avoided.

---

## C13. LAN backend discovery (UDP beacon + scan)

### What problem does it solve?
University Wi-Fi DHCP often changes the laptop’s IP. Hardcoding `http://192.168.x.x:8000` breaks every day.

### What we built
- A small **UDP beacon** announcing `VISIONNAV_READY http://IP:8000`.  
- Phone-side discovery: try known URLs, listen for beacon, optionally scan the local `/24` for `/ready`.

### Why
Makes demos practical when the network changes, without forcing the user to type IPs.

---

## C14. YOLOv8n (object detection)

### What is object detection?
A computer-vision task that finds objects in an image and returns bounding boxes + class labels + confidence scores.

### What is YOLO?
YOLO (“You Only Look Once”) is a family of single-stage detectors optimized for speed. **YOLOv8n** is Ultralytics’ nano variant (smaller/faster).

### What does it do in VisionNav?
Every frame (server-side), YOLO detects target classes:
- **person**
- **car**
- **bus**
- **truck**

Default confidence threshold is about **0.20** (tunable), chosen because night rear bus boards/objects can score low.

### Why detection is needed
Without knowing *where* the bus/person is in the image, we cannot:
- sample depth for that object,  
- crop the bus for OCR,  
- say “left / straight / right”.

### Why YOLOv8n vs alternatives?

| Detector | Reasoning |
|---|---|
| **YOLOv8n** | Strong speed/accuracy balance; easy Ultralytics API; suitable for near-real-time laptop inference |
| YOLOv5 | Older generation; still usable, but v8 is the current Ultralytics path |
| Faster R-CNN | Typically more accurate but too slow for interactive frame streaming |
| SSD/MobileNet-SSD | Faster/lighter, often weaker on smaller or distant objects |

### Limits
Misses under glare/occlusion; confidences are probabilistic, not ground truth.

---

## C15. ByteTrack (multi-object tracking)

### What is tracking?
Tracking assigns a **persistent ID** to the same physical object across consecutive frames.

### Why tracking matters in VisionNav
If every frame treats a person as a brand-new object:
- distance speech flickers,  
- OCR cannot stabilize on “the same bus”,  
- EMA smoothing has nothing stable to attach to.

### What ByteTrack does
Associates detections over time, including using lower-confidence boxes more cleverly than classical SORT in many cases.

### Why ByteTrack vs DeepSORT / SORT?
- **ByteTrack** is the **implemented default** in this repository.  
- **DeepSORT** appears in documentation as a future/swap option but is **not the running production path** — do not claim DeepSORT is active.  
- SORT is simpler but generally weaker with occlusions/low scores.

---

## C16. Depth Anything V2 Metric (monocular depth)

### What is depth estimation?
Predicting how far scene points are from the camera.

### Monocular vs stereo
- **Stereo:** two cameras + calibration → geometric triangulation (high precision when calibrated).  
- **Monocular:** one camera + a learned model → depth prediction (works on a normal phone camera stream).

### What Depth Anything V2 Metric does
It predicts a dense depth map with values intended as **metres** (metric), with indoor/outdoor model variants.

### What VisionNav does with the depth map
For each tracked object’s bounding box, it samples a **center region** (more stable than a single pixel), converts to metres, clamps to a valid range (about 0.5–80 m), then applies **EMA smoothing**.

### Why metric monocular depth for this FYP?
Phone demos rarely have a calibrated stereo rig. Geometric pinhole distance using assumed object sizes fails when the object is cropped or very close. Depth Anything V2 Metric gives usable metre estimates without per-phone stereo calibration.

### Alternatives compared

| Method | Pros | Cons | Role here |
|---|---|---|---|
| **Depth Anything V2 Metric** | Metres, no stereo cal, works when partially in frame | Compute cost | **Active backend** |
| MiDaS | Well-known monocular | Often relative depth, not true metres without calibration | Benchmark/comparison |
| Geometric pinhole | Simple math | Breaks for cropped/close objects; focal length mismatch phone vs laptop | Disabled for phone path |
| Stereo SGBM / RAFT | High precision | Needs dual cameras + calibration file | Optional if calibrated |
| Metric3D | Candidate | Mobile/checkpoint path not primary | Future/TODO in config |

### Why input size 322?
Project measurements on laptop CPU showed roughly:
- 518 → ~2.4 s  
- 322 → ~0.51 s  
with depth values staying within about ~5% across sizes. **322** was chosen as a speed/accuracy compromise for interactive demos.

### EMA (Exponential Moving Average)
Formula idea:  
`smooth = α * new + (1-α) * old`  
With α ≈ **0.35**: responsive enough for safety, stable enough to avoid noisy speech.

---

## C17. EasyOCR (bus board reading)

### What is OCR?
Optical Character Recognition — converting pixels of text into characters.

### What EasyOCR does in VisionNav
On a **bus crop** (not the whole street image):
1. Run EasyOCR (English).  
2. Parse route codes (FR-7, FR-07, FR 7, etc.) and destination aliases.  
3. Match against `routes.json` (Green/Orange + feeders from project snapshot).  
4. Apply repair heuristics for common near-misses (e.g. difficult LED boards).  
5. Publish only after **3-of-5** agreement for the same route/direction state.

### Why only every ~6 frames?
OCR is expensive (hundreds of ms). Running it every frame would destroy latency. Detection/tracking still run more frequently.

### Why EasyOCR vs ML Kit / Tesseract / Cloud Vision?

| Option | Pros | Cons | Decision |
|---|---|---|---|
| **EasyOCR on server** | Same Python pipeline as YOLO/depth; full control; custom match/repair | Heavy; LED nights hard | **Chosen** |
| ML Kit on phone | On-device | Splits bus crop/OCR away from server tracks; sync complexity | Not primary bus OCR |
| Tesseract | Free classic | Weaker on skewed scene text | Not primary |
| Google Cloud Vision | Strong accuracy | Cost, privacy, continuous-upload dependency | Avoided for continuous stream |

### Why 3-of-5 stability?
A single wrong OCR frame must not tell a VIP to board the wrong bus. Stability is a safety filter.

### Shared destination names
Words like **PIMS** or **Barakahu** appear on multiple services. Without a clear route code, the system refuses to guess a unique route. This is intentional conservative behavior.

---

## C18. Fleet appearance scoring (HSV livery)

### What
A computer-vision heuristic that scores how much a bus crop looks like expected **green/blue** fleet colours in a mid-body band.

### Why
When several vehicles are visible, OCR should prefer likely CDA/feeder buses.  

### Important
Non-matching buses are **not deleted**; they are only ranked lower. Safety-critical detection of “a bus is near you” remains.

---

## C19. AnnouncementManager (speech policy)

### What problem it solves
The backend may return many objects. Speaking everything would overwhelm a VIP.

### Priority policy (conceptual)
1. **Urgent proximity** (very near obstacles) first.  
2. **Stable bus route** confirmation when relevant.  
3. Otherwise nearest relevant object with distance + left/straight/right.  
4. Navigation turn instructions can preempt less critical camera chatter.  

### Why this is a “technology” worth explaining
Assistive systems fail not only from bad models, but from bad **human factors**. Priority speech is part of the system design.

---

## C20. SessionManager and API key

### Session
Only one phone should own the live tracker/OCR state at a time (lease-based). This prevents mixed histories.

### API key (production)
Protects the backend from anonymous abuse when exposed beyond a private demo network.

---

## C21. PyTorch / Transformers / Ultralytics / OpenCV (supporting stack)

| Library | Role |
|---|---|
| **Ultralytics** | YOLOv8 model load/infer |
| **PyTorch** | Deep learning runtime for depth (and YOLO backend) |
| **Hugging Face Transformers** | Depth Anything V2 Metric model hosting/load path |
| **OpenCV** | Image decode, crops, geometry, optional stereo |
| **EasyOCR** | Scene text recognition |
| **NumPy** | Array math for boxes/depth sampling |

---

# PART D — COMPLETE FUNCTIONAL FLOWS (STEP BY STEP)

---

## D1. Flow: Plan a bus trip → Yes → Navigate → Scan

1. User opens Vision Nav.  
2. User says **plan a bus trip**.  
3. App asks for destination.  
4. User says e.g. **Karachi Company**.  
5. `DirectBusPlanner` matches destination to mapped CDA knowledge.  
6. App obtains GPS origin.  
7. App enumerates journeys for current Islamabad time.  
8. App selects boarding option and optional walking-distance verification via ORS.  
9. App speaks short itinerary + next scheduled bus wait.  
10. App enters **yes/no-only** listening mode (~15 seconds, with retry).  
11. **If YES:** app returns a `TripWalk` result to Home logic — **same outcome as tapping “Yes, walk to mapped stop”**.  
12. Home starts ORS walking to boarding coordinates (kerb estimate when available).  
13. User hears left/right guidance; camera may announce nearby obstacles.  
14. On arrival, scanner mode emphasizes bus confirmation + facing coach.  
15. EasyOCR stable match speaks route/direction; user still confirms with driver.

**If NO:** trip is cancelled and the planner closes (spoken path).

---

## D2. Flow: One camera frame on the server

1. JPEG received + session validated.  
2. YOLO detects target classes.  
3. ByteTrack updates IDs.  
4. Depth Anything builds metric depth map (input size 322).  
5. For each track, sample center-region depth → EMA.  
6. For bus tracks, maybe run OCR this frame (interval).  
7. Fleet score may influence which bus OCR prefers.  
8. Route matcher + stability window.  
9. JSON response to phone.  
10. AnnouncementManager speaks according to priority.

---

## D3. Flow: Voice command routing

1. STT returns a phrase.  
2. Normalize text (lowercase, strip punctuation).  
3. Screen-specific handler tries first (e.g. destination planner).  
4. If awaiting yes/no, **only** yes/no are accepted — never treat as a new destination.  
5. Else global commands (open settings, etc.).  
6. Else destination / screen-specific free text.

---

# PART E — DATA AND ASSETS

| Asset | Meaning |
|---|---|
| `direct_bus_routes.json` | Planner routes/stops/schedules knowledge |
| `transit_stops.json` | Gazetteer for spoken stop resolution |
| `bus_trip_options.json` | Manual picker options |
| `pipeline/bus_route/routes.json` | OCR route/destination database |
| CDA catalog docs | Source audit notes and conflicts preserved |

---

# PART F — EVALUATION (HOW TO SPEAK NUMBERS)

## Measured
- **Median frame RTT:** about **1120.2 ms** (bus-video replay evaluation, hundreds of frames).  
- **p95 RTT:** about **3585.5 ms**.  
- **Offline bus recognition on 2 clips:** perfect score on that tiny set (route and direction confirmation), with OCR repair — **not** a large live field study.

## Awaiting / protocol-ready
- Detection precision/recall/mAP  
- Depth MAE/RMSE/AbsRel against tape-measured distances  
- Journey completion rate and SUS usability

**Defense sentence:**  
“We have an integrated system and measured end-to-end latency; perception quality metrics beyond the offline OCR clips follow our evaluation protocol and are not over-claimed.”

---

# PART G — LIMITATIONS, RISKS, FUTURE WORK

## Limitations
1. Published schedules ≠ live bus positions.  
2. OCR weak on some night LED boards.  
3. OSM/CDA mapping gaps for some corridors.  
4. Compass drift near metal.  
5. Wi-Fi dependency for local server demo.  
6. Single active camera session.  
7. Latency around one second median — usable assistive cueing, not instantaneous.

## Future work
- Larger real-user studies (SUS, completion).  
- Physical depth ground-truth evaluation.  
- Stronger night OCR / specialized LED models.  
- Optional lighter on-device models.  
- Official live transit API if/when available.  
- Complete DeepSORT path only if ByteTrack proves insufficient.

---

# PART H — FORMAL VIVA ANSWERS (LONG FORM)

### 1) Summarize your project.
VisionNav is an assistive navigation system for visually impaired users. It plans Islamabad CDA bus trips from speech, guides the user on foot to a mapped boarding stop using GPS and OpenRouteService, and uses a FastAPI computer-vision backend with YOLOv8, ByteTrack, Depth Anything V2, and EasyOCR to speak obstacle distances and confirm bus route and direction.

### 2) What is your contribution?
The contribution is the **integrated assistive pipeline**: spoken CDA-aware trip confirmation, pedestrian guidance to the boarding point, and synchronized vision feedback for obstacles and bus identification — engineered for demo deployment (Docker, LAN discovery, accessibility-first UI), not a single isolated model notebook.

### 3) Why client–server?
Because continuous detection, metric depth, and OCR together are too heavy for a comfortable on-phone FYP demo, while accessibility UI, GPS, and routing naturally belong on the phone.

### 4) Why not Google Maps Directions?
ORS was chosen for pedestrian routing with academic/demo-friendly key setup and OSM alignment. Google is strong but commercially heavier for our setup.

### 5) Why not ML Kit OCR?
Bus OCR is tied to server-side bus crops, tracking IDs, stability windows, and fleet ranking. Keeping OCR in the Python pipeline avoids splitting perception across devices.

### 6) Is your distance accurate?
We use metric monocular depth with EMA smoothing. It is suitable for assistive warnings. Formal MAE/RMSE against physical references is part of the evaluation protocol and should not be over-claimed if not finalized.

### 7) Do you track live buses?
No. We use published CDA schedule knowledge. Live vehicle tracking would require an official feed we did not integrate.

### 8) How do you prevent wrong bus announcements?
Bus-only crops, route database matching, conservative handling of shared names, 3-of-5 stability, opposite-direction messaging, and human confirmation.

---

# PART I — ROMAN URDU DEEP EXPLAINER
## (Group member ke liye asaan lekin poori tafseel)

### Project ki bunyad
Visually impaired user ko Islamabad mein bus catch karna mushkil hai. Usay chahiye:
- stop tak awaaz se rasta,  
- paas ki cheezon ki doori,  
- sahi bus ka board padhna.

VisionNav phone + laptop mil kar yeh madad karta hai.

### Phone kya karta hai?
Flutter app user se baat karti hai (sunti + bolti hai), GPS se location leti hai, ORS se walking route mangwati hai, CDA schedule se trip plan karti hai, camera se picture bhejti hai.

### Laptop kya karta hai?
FastAPI server picture pe YOLO se objects dhundhta hai, ByteTrack se unko frame-by-frame follow karta hai, Depth Anything se metres doori nikalta hai, EasyOCR se bus wala text padhta hai, phir JSON mein jawab bhejta hai.

### YES/NO kyun zaroori hai?
Trip offer ke baad user confirm kare ke woh walking start karna chahta hai. YES bilkul usi tarah kaam karta hai jaise button “Yes, walk to mapped stop”. NO plan cancel/close karta hai. YES ko destination likhne nahi dena — yeh safety + UX dono ke liye zaroori hai.

### Har technology ek line mein
- **Flutter:** app banana  
- **STT/TTS:** sunna/bolna  
- **GPS/Compass:** kahan ho / kidhar muh karo  
- **ORS:** walking ka rasta  
- **Nominatim + Gazetteer:** naam se location  
- **CDA data:** kaunsi bus/stop/schedule  
- **FastAPI/Docker:** AI server chalana  
- **YOLO:** object dhundna  
- **ByteTrack:** same object yaad rakhna  
- **Depth Anything:** doori metres mein  
- **EasyOCR:** bus board padhna  
- **3-of-5:** galat board announcement rokna  

### Defense mein yeh mat bolna
- “Hamare paas live bus GPS hai.”  
- “DeepSORT chal raha hai.” (chal nahi raha; ByteTrack chal raha hai)  
- “OCR har haal mein 100% field pe perfect hai.” (2 offline clips alag baat hai)

### Defense mein yeh zaroor bolna
- Assistive system hai, autonomous driver nahi.  
- Phone UI + server vision split intentional hai.  
- Latency roughly ~1.1 s median measure hui.  
- Schedules published hain, live tracking nahi.  
- User/driver confirmation still recommended.

---

# PART J — 60-MINUTE STUDY PLAN FOR A NEW GROUP MEMBER

1. **0–10 min:** Part A (problem + definition).  
2. **10–20 min:** Part B architecture; draw it from memory.  
3. **20–40 min:** Part C technologies one by one (YOLO, Depth, OCR, ORS, Flutter).  
4. **40–50 min:** Part D flows; rehearse demo script aloud.  
5. **50–60 min:** Part F metrics + Part H viva answers.

---

# PART K — CLOSING STATEMENT (FORMAL)

VisionNav demonstrates a practical assistive pipeline for visually impaired urban bus travel in the Islamabad CDA context. It unifies spoken itinerary confirmation, pedestrian routing to a mapped boarding stop, and server-side computer vision for obstacle distance awareness and bus-board identification. The design deliberately separates interaction/navigation on the phone from heavy perception on a FastAPI backend, enabling a reproducible Docker-based demonstration while remaining explicit about schedule limitations, perception uncertainty, and the continuing need for human confirmation.

---

*End of formal defense notes. Source of truth: VisionNav repository (Flutter app, Python pipeline, docs).*
