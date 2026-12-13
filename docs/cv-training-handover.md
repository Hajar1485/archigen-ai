# CubiCasa5K fine-tuning pilot

## Classical CV integration freeze

The three user-operated imports exported metric JSON and interactive 3D without geometry edits. The final browser replay also exported all three with zero geometry edits. The studio shows 5 physical spaces from 8 floor rectangles. The one-bedroom and two-bedroom each show 7 spaces from 13 rectangles. Their respective door and window counts remain 5/5, 7/6 and 7/5.

The Santa Clara type 2 bedroom openings follow the closed leaves across the vertical jamb-to-jamb gaps. On the cropped raster their opening spans are at x=814 and x=1019.5, each from y=495 to y=616. The horizontal strokes are the open leaves shown by the swing symbols. The extractor now requires the arc, leaf root and opposite end of the gap to agree. Existing drawn opening widths represent the wall cuts. The nominal size of the door leaf in the printed schedule is a separate measurement.

The optional `import_metadata.spaces` lists the rectangle IDs in each physical space. The 2D viewer uses one label per space without drawing the internal rectangle seams. The access checker joins floor tiles across unblocked shared edges and uses doors to cross walls. It still reports spaces behind blocked seams or reachable only through windows. No access warnings remained on the three test drawings.

Optional Windows OCR copied BEDROOM 1, BEDROOM 2, BATH and GREAT ROOM from the Santa Clara drawing. The dimensioned Sacramento crops supplied no printed room names, so the spaces start unnamed. The browser verified manual naming, revalidation and export. On hosts without an OCR engine or the requested language, naming is manual.

The five protected browser imports selected the same CNN checkpoint and reproduced their prior pixel and metric walls, rooms and openings exactly. The application suite passed 174 tests with four skips. The isolated CV suite passed 31 tests and the JavaScript suite passed 17. The baseline measurements below precede this refinement. The final evidence is in `.local-review/experiments/human-usability/freeze/`. Keep OpenCV primary and retain the pinned CNN fallback. The three plans verify the focused supported workflow.

## OpenCV workflow for dimensioned drawings

Automatic mode first measures thick horizontal and vertical wall strokes. OpenCV filters thin annotation strokes, tracks supported gaps, and recognizes symbols for glazed bays and door leaves. The directional wall filter adapts the straight-run idea from PR #6 without importing its metric assumptions. When this path cannot produce a closed, usable draft with supported exterior and glazing evidence, the worker can use the existing CubiCasa5K path. Users can also select either method in the import panel.

The measured wall network goes directly to pixel geometry. Enclosed floor area is partitioned into rectangles for the canonical schema without generating new walls at their seams. The importer attaches openings to measured faces, applies the two-point metric calibration, runs the existing completed geometry checks and publishes through the existing 2D and Three.js views. A failed import holds the previous model behind an explicit restore button. Tracing starts from a blank overlay and reuses the wall, room and opening edit controls.

### Focused acceptance

| Drawing | Calibration | Walls | Floor rectangles | Doors / windows | Correction edits | OpenCV processing |
|---|---:|---:|---:|---:|---:|---:|
| Sacramento studio | 20 ft = 6.096 m | 12 | 8 | 5 / 5 | 0 | 283 ms |
| Sacramento one-bedroom | 20 ft = 6.096 m | 17 | 13 | 7 / 6 | 0 | 166 ms |
| Santa Clara two-bedroom | 32 ft = 9.7536 m | 16 | 13 | 7 / 5 | 0 | 189 ms |

Each produced a calibrated canonical JSON download and rendered in the two viewers. Visual checks compared the dwelling envelope, partitions and detected doors and windows with the source overlays. The porch and external equipment stayed outside the building geometry. On the studio the existing CNN fit had two floor regions, two attached openings and six unresolved opening diagnostics. OpenCV recovered the enclosed floor and attached ten openings. The CNN recorded 7.95 s for inference and 3.88 s for postprocessing. The OpenCV column measures extraction, excluding worker startup and browser interaction. The first studio preview API request took 2.34 s including startup.

The studio was also replayed from an empty guided draft in the browser. A script drew 12 wall bands and 10 openings, then checked calibration, validation, download and both views. These 22 traced elements measure scripted edits only. Human correction time and time savings remain unmeasured.

The previous five browser imports still pass through automatic selection with the CNN fallback and preserve their pixel geometry, opening kinds and attachments. Four match the prior metric geometry exactly. The two calibration clicks for the 400 sq ft Carpinteria drawing differed by a combined 1.4 px along the measured span. Its scale changed by 0.20%, and all pixel coordinates agree after removing that scale factor.

Regression results were 173 application tests passed with four skipped, 28 isolated CV tests passed, and 17 JavaScript tests passed. Browser checks covered download parity with the validated payload, both viewers, guided tracing and hiding the previous model after an invalid upload.

The three drawings are a focused acceptance check for axis-aligned, high-contrast construction drawings. Room types are generic in the classical path. One physical room may require several floor rectangles, and the existing access checker can warn about those rectangles across open floor seams. Door heights and window sills retain the import defaults when the drawing supplies no vertical measurements. Check the source overlay for missed symbols on other drawing styles, including unfilled walls and unusual door symbols. Results, source references, overlays, and browser captures are local in `.local-review/experiments/human-usability/`.

## Wall-first repair drafts at `c79b2cd`

**Decision.** Retain for supervised repair. The fallback recovers substantial opening evidence in incomplete drafts. Automatic delivery remains unreliable. Keep the original checkpoint, secondary decoder, existing automatic path and completed geometry validation. No training or independent evaluation was run.

The previous global fit required a connected graph, a rectangle for every region and a host for every opening. A single detached partition or bad observation could prevent fitting an otherwise well-supported entry and every door along it. After primary and strict global fitting fail, `plan_import/optimizer.py` now reuses the measured wall cells and CP-SAT model within the same three-second budget. It can leave failed regions and previously unresolved openings pending. Exterior openings need one supported side. Interior openings still require both sides. A shared area can occupy part of a cell. No partition is drawn across an open transition.

The draft must preserve previous room footprints within the fitter's overlap tolerance and existing bay spans, hosts and corresponding rooms, and strictly reduce the set of pending primary openings. It remains blocked by an explicit error. Complete splits of one mask can be reviewed when neighbouring room bounds remain unchanged. Confirmation records ordinary replace/add edits and reruns the regular importer. Undo restores the group together. Wall edits trigger the existing refit. No confirmation can override validation.

### One cached development replay

Used the 20 saved selected-resolution analyses from `.local-review/experiments/opening-decoder/` and its paired baseline. Reference geometry was read for offline scoring only. Object scores include pixel drafts, using IoU ≥ 0.50. These are separate from automatic successes.

| Metric | Before | With draft fallback |
|---|---:|---:|
| Door precision / recall | 88.75% / 55.47% | 89.25% / 64.84% |
| Window precision / recall | 93.75% / 72.82% | 93.98% / 75.73% |
| Room precision / recall | 90.18% / 73.72% | 87.30% / 80.29% |
| Wall precision / recall | 62.54% / 63.16% | 62.54% / 63.16% |
| Correct wall parents | 128/146 (87.67%) | 140/161 (86.96%) |
| Automatic topology | 7/20 | 7/20 |
| Valid metric JSON with known scale | 2/4 | 2/4 |
| Items in the review queue | 142 | 122 |

Six drafts changed. Additional matches were 1241 (+3 doors), 1846 (+1 door and 1 window), 1066 (+6 doors), 7799 (+1 door), 14017 (+1 door) and 14026 (+2 windows). All 15 were previously matched primary polygons. No previous opening match was lost. One more placed door on 1241 missed the position threshold. Of the 15, 12 matched their wall parent, 13 matched adjacent rooms, and 11 satisfied both. For adjacency, compare matched fitted room IDs with the reference rooms covering probes two pixels beyond each reference wall face at the aperture midpoint. This is an offline proxy. The additions on 1846 and 7799 failed the wall-parent check. One room on 7799 and one on 14026 lacked a matching reference for the new opening. Rooms increased from 101/112 to 110/126 matched/predicted against 137 references. Five additional unmatched rectangles and the lower parent accuracy are reasons to keep the results in review.

Mean cached resolution of geometry took 238 ms per plan, including 44 ms in the incremental solve on average (4 ms median, 651 ms maximum including first CP-SAT use). The process peaked at 121.8 MiB. The largest increase in process high-water mark during a draft solve was 41.5 MiB. These in-process measurements exclude inference and do not isolate allocator reuse.

### Correction effort and delivery

Headless checks used cached predictions with the real import API and editor. On 1066, one confirmation replaced manually selecting a horizontal cut and placing it on the drawing. Both approaches encode two edits and yield 10 matched rooms, eight matched doors and five matched windows. The new preview shows all six recovered doors before editing. On 1241, removing one surplus wall projection still sufficed for assisted pixel topology. On 14017 the proposed split left six pending openings and an irregular living area. Undo and recheck restored the initial geometry on both split cases. No verified scale was used for these examples. The existing metric viewer plan stayed intact.

11750 and 11859 are regression cases. Their final browser geometry and edit counts were unchanged (10 edits with valid assisted topology, 17 with four errors respectively). Both Carpinteria ADUs, 2148, 5640 and the controlled import reproduced exact metric room, wall and opening geometry in both viewers. Application tests passed 172 with four skips, isolated CV 28 and JavaScript 17. Local evidence is in `.local-review/experiments/wall-first/`, including `paired.json`, replay scripts, overlays and browser decisions.

**Next step for human testing.** Use the French import guide. Give reviewers an unprompted task on a readable single-level plan with a verified dimension. Counterbalance comparable drawings across the prior and current workflows. Include a merged entry, an exterior projection and an open living area. Ask reviewers to verify the overlay, correct it, then calibrate and inspect both viewers or explain why they stopped. Record elapsed active time, selections, traces, confirmations, undos, abandoned attempts and errors still present in the delivered plan. Have a second person check entrances, room count, missing or extra partitions and each opening's host and neighbours against the source. Report unsuccessful attempts as well as completions. Queue length and scripted actions cannot establish human time savings. Do not expand automatic delivery until architectural errors and review time are acceptable in that test.

## Secondary opening decoder at `dad1ba1`

The decoder checks connected regions in the door and window probability maps, directional endpoint peaks and an aligned measured wall band. A candidate needs continuous class support across its span and must be distinct from existing detections. A strong candidate can attach after the primary wall and room fit when it has a unique compatible host, valid room contacts and no overlap. Other candidates appear in the editor for confirmation, repositioning or removal. The decoder supplies no walls. Resolution and wall-mask selection still use primary evidence. Calibration and completed geometry validation apply as before.

All 20 development candidates and both target traces used raw caches keyed to the published checkpoint and the selected resolution. Two protected inputs lacked raw caches and received one local CPU forward each at their recorded resolution. Production decoding replayed both target proposals from the cached tensors. References were used offline after production candidate generation.

| Development metric | Before | After |
|---|---:|---:|
| Door precision / recall | 88.75% / 55.47% | 88.75% / 55.47% |
| Window precision / recall | 93.67% / 71.84% | 93.75% / 72.82% |
| Correct wall parents | 127/145 | 128/146 |
| Valid automatic topology | 7/20 | 7/20 |
| Valid automatic metric export | 2/4 | 2/4 |

Five proposals matched previously unmatched reference openings at IoU ≥ 0.50. The window on 6320 attached automatically and brought the total to eight fitted openings. Four doors across 7799, 14599 and 8079 remained visible for review. Room and wall scores stayed at 101/112/137 and 192/307/304 matched/predicted/reference. Median decoder overhead was 50 ms per cached resolution. The largest additional process peak during a decode step was 28.7 MiB. These measurements cover decoder replay. Production runs the secondary decoder on the resolutions already attempted by the model selector.

- **11750.** The recovered bedroom door matched its reference polygon at IoU 0.52. It attached after wall correction, saving one manual trace versus the preceding repair workflow (8 → 7 traces, 11 → 10 net edits). Assisted topology stayed valid. Door/window matches remained 3/7 and 5/5, with 6/8 correct wall parents. Automatic placement without edits still lacked the host span.
- **11859.** The bedroom and entry proposals scored IoU 0.85 and 0.72. The user can confirm the entry in one click after correcting its wall. This replaced the manual entry trace. The bedroom still lacked a valid attachment and remained visible. The assisted result retained 17 net edits, four geometry errors, one matched door and two matched windows.

The headless runs measured saved actions and export safety. They provide no estimate of human review time. All five protected imports reproduced exact metric geometry, with successful export and both viewers. Targeted browser outputs remained pixel drafts with previous metric plans intact. Application tests passed 171 with four skips, isolated CV tests passed 28, and JavaScript passed 17.

Of 85 reference openings still unmatched in final development geometry, **52 already had a matching primary polygon**. Among the remaining 33, 24 had strong class evidence, eight had weak evidence and one was intermediate. This audit used class-winning pixels with probability ≥ 0.46 inside reference polygons, classifying ≥ 50% coverage as strong and < 20% as weak. Matching polygons can still be fitted imprecisely or fail room attachment. The largest remaining loss is downstream of decoding. Keep this decoder for its narrow gain. The data do not establish a material reduction in overall repair effort or justify retraining. Results and browser overlays are in `.local-review/experiments/opening-decoder/`.

## Targeted opening recovery at `a1bba49`

The final fitter now retries attachment after wall alignment when unresolved openings coincide with failed room fits. It separates a cell from a merged mask only when measured walls enclose a near-rectangular cell, one source mask covers it, and a uniquely supported opening needs its wall face. Each room used for placement must pass the normal room fitter. Remaining room-fit failures still block export. The retry must preserve accepted room bounds and opening geometry, reduce unresolved openings and keep the room error count at or below its original value. Exterior and interior attachment rules, duplicate handling, canonical validation and inference selection retain their existing criteria.

The editor shows unresolved candidates and gives specific feedback for conflicting openings. After a wall edit, a debounced pixel check refits the walls and rechecks the original openings. The reviewer can also retain proposed enclosed rooms in one action while redrawing the rest of a merged detection.

### Where the opening evidence went

The decoded analyses were already cached. The corresponding selected-resolution tensors were absent, so two CPU forwards with the published weights regenerated them at 768 px for 11750 and 512 px for 11859. Replayed openings exactly matched the saved software detections. The per-opening trace compared probabilities, decoder output, filtering, raw wall bands, aligned wall bands, room contacts and final placement. Reference geometry was used in offline scoring and diagnostic comparisons.

- **11750.** All six decoded doors and five decoded windows survived filtering and each had a unique geometric host after 24 wall bands became 13 aligned spans. Nine openings lacked the required fitted room contacts, including all six doors. The lower bedroom doorway had mean door probability 0.78 and won its class on 82% of the annotated span, yet no decoder polygon overlapped it. This is evidence of loss during polygon extraction. The manual draft added this doorway and its wall, alongside room corrections.
- **11859.** The decoder produced one door and five windows. One window was filtered for insufficient continuous evidence. The four surviving windows had geometric host spans, but the fragmented enclosure classified those spans as interior and none had the required room contacts. Wall-only corrections restored the façade classification and one window attached. For six of nine annotated doors, the door class won on 0–3.5% of the annotated area. Two more openings had stronger evidence, winning on 51% and 58% of their area, while neither had an overlapping decoded door polygon. The remaining door was decoded. The evidence supports checking polygon extraction around strong door spans before deciding on any training change.

### Measured outcome

Each class gives **matched / predicted / reference** at IoU ≥ 0.50. Parent counts cover matched openings with known reference walls.

| Case | Valid topology before → after | Rooms | Doors | Windows | Correct parents |
|---|---|---|---|---|---|
| 11750 automatic | No → no | 2/2/8 → 6/7/8 | 0/0/7 → 0/1/7 | 2/2/5 → 3/3/5 | 2/2 → 3/3 |
| 11750 assisted | Yes → yes | 8/9/8 | 3/7/7 | 5/5/5 | 6/8 |
| 11859 automatic | No → no | 1/1/9 | 1/1/9 | 0/0/3 | 0/1 |
| 11859 assisted | No → no | 5/5/9 | 1/1/9 | 2/3/3 | 3/3 |

Wall matches held at 6/13/16 for 11750 and at 15/30/27 automatic and 18/26/27 assisted for 11859. On 11750 the single new fitted door missed the benchmark overlap threshold. The browser produced the same assisted scores with 8 draw operations plus one retain action, versus 11 draws previously. Both drafts applied 11 geometry edits. With the other browser runs finished, replay and pixel checks took 5.16 s versus the earlier 7.39 s. A concurrent run took 16.08 s, so the action reduction is the stronger measurement. Actual reviewer time remains unmeasured. On 11859 an automatic pixel check replaced a manual validation click. The browser still required 17 edits and retained four geometry errors.

The paired 20-plan development replay used the same adaptive selections on both passes. Topology remained 7/20 and automatic metric export 2/4. Door precision and recall remained 88.75% and 55.47%, and window precision and recall remained 93.67% and 71.84%. Attachment remained 127/145. Room and wall matches were unchanged. Median cached topology time was 0.107 s in the saved baseline and 0.144 s in this replay.

All five protected browser imports reproduced their exact metric geometry. Assisted 8344 passed canonical export and both viewers, with an opening offset differing by 8.9 × 10⁻¹⁶ m from browser click rounding. Targeted images remained in the pixel review workflow and preserved the displayed metric plan. Application tests passed 169 with four skips, isolated CV tests passed 27 and JavaScript tests passed 17.

The targeted repair saves drawing actions on one case. Broad automatic fidelity and routine delivery readiness remain unresolved. Evidence is in `.local-review/experiments/opening-attachment/`, including `dense-trace.txt`, `geometry-trace.txt`, `development.json`, `targeted-scores.json`, browser records and overlays.

## Repair workflow frozen at `05ab024`

The editor now admits drafts with usable source evidence regardless of the number of correctable errors. It retains the original detections and explicit edits across failed checks. Source selection, wall endpoint adjustment, room splitting, opening placement, undo and pixel feedback are covered in the [French guide](cv-import-user-guide.md). The edit budget is 128 pending changes. The published model, automatic fitter, solver, calibration, completed geometry validation and viewers are unchanged.

### Targeted browser recovery

These are known regression cases. Headless Edge used image-hash-matched, cached published predictions. Edits came from raster and detection overlays. Saved browser decisions were hashed before scoring against the previous offline references. Each class gives **matched / predicted / reference** at IoU ≥ 0.50. Parent counts cover comparable matched openings. Times measure the final browser action sequence including intermediate and final pixel checks, excluding source interpretation, upload and prior attempts. Human review time is unknown.

| Plan | Errors before → after | Edit actions / net edits | Seconds | Rooms | Walls | Doors | Windows | Parents |
|---|---|---|---:|---|---|---|---|---|
| 435 | 12 → 0 | 25 / 25 | 8.95 | 6/6/6 | 8/10/10 | 5/6/6 | 2/3/2 | 7/7 |
| 1293 | 15 → 0 | 14 / 12 | 10.09 | 5/5/5 | 9/12/15 | 4/6/6 | 3/3/5 | 6/7 |
| 11750 | 14 → 0 | 11 / 11 | 7.39 | 8/9/8 | 6/13/16 | 3/7/7 | 5/5/5 | 6/8 |
| 11859 | 36 → 4 | 17 / 17 | 7.07 | 5/5/9 | 18/26/27 | 1/1/9 | 2/3/3 | 3/3 |

All four opened with editable detections and retained the first edit after a failed check. Three reached valid pixel topology. **None met the earlier usable fidelity floor.** The plans lack verified scales. All four withheld export and preserved the current metric plan.

- **435** required excluding adjacent-unit fragments, including 19 removals in total. One extra window candidate lowered window precision to 2/3.
- **1293** needed a bathroom boundary, openings and a second adjustment at the entry. Several walls and openings still failed to match. The first 12-edit attempt took another 5.44 s before replay with two revisions.
- **11750** required six replacement rectangles and five additions, including a wall and a door. Open living zones were subdivided and only three of seven doors matched.
- **11859** needed extensive retracing. The visible threshold at the end of the entry hall was marked as the entrance. Two room-fit errors and two opening-adjacency errors remained. Other unmarked gaps were too ambiguous to classify confidently. The earlier 15-edit pass took 7.18 s.

Two completeness checks exercised valid layouts. On **4535**, replaying five existing edits reached a valid draft. Adding the visible lower exterior door preserved validity with nine fitted door candidates, seven matched against ten references (six edits total, 3.57 s). On **3676**, the automatic result allowed direct selection, a temporary split, pixel check, undo and a wall revision (2.22 s). Only 4/10 reference wall spans matched afterward. Neither case reached the fidelity floor.

### Regression checks and next decision

Application tests passed 167 with four skips. The isolated CV suite passed 27 with the application-only fixture disabled, and JavaScript passed 17. The five protected browser imports retained exact room, wall and opening geometry. Calibrated assisted plan 8344 rendered 8 rooms, 12 walls and 16 openings in 2D and Three.js. One opening offset differed from the previous run by less than 10⁻¹⁴ m due to click-coordinate rounding. Downloads matched the current API plans. Blank and corrupt inputs, duplicate openings, missing rooms, undo and export blocking were checked. Evidence and drivers are in `.local-review/experiments/repair-workflow/`, including `scores.json`, `*-result.json`, `*-fit.png` and `viewer-*/`.

**Keep delivery limited to supervised demonstrations.** Access to correction is resolved. Missing or misplaced openings, inconsistent wall spans and substantial manual work still limit fidelity. For a final decision, reserve eight fresh single-level residential drawings, preferably six with verified dimensions, balanced between simple and moderately complex layouts. Freeze criteria before use, retain the existing fidelity and effort thresholds, time real reviewers, and require safe export plus source comparison in both viewers for dimensioned successes. This set has not been run.

## Historical independent delivery decision before repair mode

The eight reserved test plans have been evaluated on frozen implementation `5883837`. Criteria were committed at `4dad9aa` before first inference. One plan passed topology automatically and three additional plans passed after source-guided browser edits. Only 3106 qualified as usable but incomplete, and none passed the full architectural fidelity criteria. All eight passed the runtime and safe export checks. The independent plans had no verified metric scale. The application is **not ready for routine supervised delivery**. Continue to use the five separately verified demonstrations for controlled presentations. Any future acceptance claim requires a fresh cohort. See the [independent report](cv-independent-acceptance.md) and [image-to-3D user guide](cv-import-user-guide.md).

Four initial uploads were locked out of correction by the nine-error limit in `delivery_state`. Plans 435, 1293, 11750 and 11859 had 12, 15, 14 and 36 errors respectively, all of eligible types and with both wall and room detections. Their assisted recovery is unmeasured. The three editable failures reached valid topology in 17 net edits, but only one met minimum fidelity. Prioritize a repair-only draft for legible plans, with source-confirmed enclosures and opening attachments before the existing export checks. This change remains proposed. Preserve the frozen results in `.local-review/experiments/independent-acceptance/`.

## Frozen supervised import workflow

Local acceptance candidate `5883837` uses the original pretrained checkpoint and the existing geometry validators. Reviewers can revise or remove original detections and their own additions, undo changes, and preview the resulting fit on the image independently of calibration. The panel accepts 32 pending edits. For a door or window, the reviewer can select a highlighted wall and mark both jambs. The measured wall band supplies the across-wall extent. Validation still determines whether the opening actually serves the adjacent rooms. The panel identifies candidate walls for unresolved openings and offers a JSON download after completed metric validation. Changing the draft, image or calibration invalidates that download.

### Development acceptance rehearsal

The original 20-plan benchmark had seven automatic topologies and two automatic exports among four verified scale references. With image-guided corrections, four **additional** plans have demonstrated valid topology (8344, 1066, 7799 and 8299). The combined counts are **11/20 topologies and 4/4 metric exports**. Four inputs had insufficient evidence for the limited correction workflow. Five remained unresolved after one review pass.

The eight previously untested review candidates were uploaded through the production import panel in headless Edge. The benchmark worker replayed the original image-hash-matched predictions. A reviewer inspected the source raster and prediction overlay, then browser automation selected elements, clicked the visible image, exercised undo, and submitted corrections. There were no direct edits to canonical JSON. Reference labels were used for offline scoring after the UI actions. Object counts below are matches at IoU ≥ 0.50 divided by the reference count, including partial fits for rejected plans.

| Plan | Net edits and purpose | Rooms | Doors | Windows | Result |
|---|---|---:|---:|---:|---|
| 1241 | 3, redraw two rooms and add vestibule | 8/8 | 6/7 | 4/4 | Rejected. One isolated wall and one unresolved opening |
| 1066 | 4, redraw two room boundaries and add two rooms | 10/10 | 8/9 | 5/6 | Valid pixel topology. Scale unavailable |
| 7799 | 3, redraw two room boundaries and add vestibule | 12/15 | 10/14 | 8/15 | Valid metric JSON, 2D and Three.js. Only 7/18 comparable openings matched the reference parent |
| 8299 | 5, remove three conflicting floor regions and redraw two rooms | 3/3 | 3/3 | 3/4 | Valid pixel topology. Scale unavailable |
| 14017 | 5, redraw three rooms and add two rooms | 8/9 | 7/8 | 4/6 | Rejected. Three unresolved opening adjacencies |
| 14599 | 4, redraw two rooms and add two rooms | 6/8 | 3/7 | 5/5 | Rejected. One unresolved opening adjacency |
| 14927 | 6, remove three small detections and redraw three rooms | 3/4 | 1/3 | 0/1 | Rejected. Irregular room fit and one unresolved opening |
| 8079 | 5, redraw hall, add two rooms, one wall band and one door | 5/5 | 2/5 | 3/3 | Rejected. Two unresolved opening adjacencies |

Each traced element took two image clicks plus target selection and a draw command. Each case included one extra undo and replay of its first edit. Automated editing through submission took approximately 5–10 seconds per case, excluding image inspection and initial inference. Human review time was not measured. Only 7799 had verified scale in this group. Pixel-only or rejected results did not replace the current metric plan or enable downloading the draft.

### Fidelity and browser regressions

* **2039** retained its automatic topology. Four optional source-guided window edits raised matched windows from 2/6 to **5/6**. All nine rooms, all eight doors and all 13 comparable opening parents matched. Scale remains unavailable.
* **8344** used eight edits in total, including the earlier combined kitchen/living room correction and a visible lower service-room partition and door. Matched rooms increased from 8/10 to **9/10** and doors from 8/10 to **9/10**. All eight windows and all 17 comparable opening parents matched. The calibrated download and both viewers passed.
* Five genuine model imports verified upload, completed metric export, 2D, Three.js and corrupt-image handling. The downloaded plan equaled the API result, and the rooms, walls and openings equaled the previous protected JSON for 2148, 5640, both Carpinteria ADUs and the controlled demonstration. A deliberate duplicate opening on a selected wall produced a blocking diagnostic. Separate browser checks exercised revision of an added room, removal and undo, pixel preview, opening-specific feedback and rejection of a blank raster. Application tests passed 164 with four skipped, isolated CV tests passed 27, JavaScript passed 17, and the final targeted import suite passed 18.

Freeze this version for **supervised acceptance testing**. A reviewer must compare the result to the source before using it. Missing partitions and room boundaries still leave genuine openings without a valid adjacent room. A valid export can also have missing elements or incorrect parent walls, as on 7799. These are the remaining blockers to dependable unattended delivery. The eight independent plans remain reserved until explicit authorization. In acceptance testing, record human time separately and score room, wall and opening completeness and parent attachment alongside export validity.

Local evidence is in `.local-review/experiments/user-review/`. `scored.json` contains all per-case fidelity counts and diagnostics. Each `*-result.json` records browser actions and elapsed interaction time. Draft overlays, downloaded metric JSONs, 3D screenshots, protected imports and regression logs are in the same directory. The scoped browser drivers and hash-keyed cache adapter are kept with the artifacts.

## Application delivery with constrained fitting and image corrections

Local implementation commit `0968a77` keeps the published model and adaptive selector. The application tries its existing reconstruction first. On failure, `plan_import/optimizer.py` tries the observed wall graph, then at most three alternatives using wall replacements measured by the CV worker from wall masks and junctions. Within each connected graph, CP-SAT selects one supported rectangle per observed room region and a feasible wall parent for every detected opening. A semantic region may split across separate wall-enclosed cells. Candidates must fit the observed floor, respect room faces and leave room interiors disjoint. The final attachment checks and the existing completed metric validator still apply. The solver has one worker, up to one second per solve and a shared three-second fallback budget. Graph preparation and final checks also take time. The fallback returns the original diagnostics when it cannot produce a complete fit.

### Paired automatic development results

The comparison used the same 20 selected adaptive predictions, current wall refinement, scoring thresholds and four verified scale references. Only local cached pretrained outputs were used for the cohort replay. SVGs supplied the independent scoring labels. The eight reserved plans were excluded.

| Metric | Previous adaptive | With fallback |
|---|---:|---:|
| Valid pixel topology | 6/20 | 7/20 |
| Validated metric exports | 2/4 | 2/4 |
| Correct opening attachments among matches with known parent | 123/141 | 127/145 |
| Room precision / recall | 90.0% / 72.3% | 90.2% / 73.7% |
| Door precision / recall | 88.2% / 52.3% | 88.8% / 55.5% |
| Window precision / recall | 93.7% / 71.8% | 93.7% / 71.8% |
| Wall precision / recall | 62.5% / 63.2% | 62.5% / 63.2% |
| Matched room mean IoU | 0.9148 | 0.9155 |
| Isolated-wall errors | 9 | 9 |
| Directionally supported wall joins | 285/318 | 285/318 |
| Median topology time in paired replay | 0.073 s | 0.107 s |
| Peak process working set in separate scoring runs | 78.3 MiB | 120.4 MiB |

The same candidate selection used a median 6.67 s of recorded inference and 5.51 s of decoding and selection. The memory comparison covers scoring and reconstruction in the application environment. A separate headless assisted import of 8344 recorded a 1,233 MiB inference-worker high-water mark.

Plan **2039** gained an automatic pixel reconstruction. The solver separated an entry detection across a wall and fit the remaining area beside the open living space. The browser displayed the fitted overlay on the original image. The benchmark matched 9/9 reference rooms, 8/8 doors, 2/6 windows and 11/17 wall segments at IoU ≥ 0.50. All ten matched openings had the correct wall parent. There is no verified scale for this plan.

### User-assisted delivery and regressions

The import panel displays measured geometry in pixels and highlights detections to review. A user can add, redraw or remove up to four detected rooms, wall bands or openings against the image. Two clicks specify a replacement rectangle, separately from the scale reference. The server verifies the original evidence fingerprint, reapplies all edits to the original prediction and repeats validation. Successful corrected exports have an `import-assisted-` ID, an explicit warning and an API review record of the edits. An uncertain or unsupported result leaves the previously displayed metric plan intact.

Before intervention, seven cases had valid topology, nine were offered limited corrections and four had insufficient evidence for that workflow. **One of the nine was attempted**. On calibrated plan **8344**, image review identified a single shared kitchen/living area. The reviewer removed the separate kitchen candidate, traced the shared room and redrew the bathroom door span. A genuine headless image import applied the three edits and rendered the validated export in 2D and Three.js. Against the annotations, all eight fitted rooms, eight doors and eight windows matched. Two reference rooms and two doors were missing. All 16 placed openings matched their wall parents. One room retained an access warning. Across both paths there are **8/20 demonstrated topologies and 3/4 demonstrated metric exports**. Recovery among the eight other review candidates is unmeasured.

All five protected image imports passed in headless Chromium, including corrupt-image handling. Their exported rooms, walls and openings matched the previous metric JSON exactly for 2148, 5640, both Carpinteria ADUs and the controlled demo. The application suite passed 164 tests with four skipped, the isolated CV suite passed 27 and JavaScript passed 17. After finalizing the overlay and review payload, the 18 import tests and the 2039 and 8344 browser paths passed.

### Delivery decision and local evidence

Keep the feature local for supervised use. Defer the independent evaluation and integration. The remaining 13 automatic failures contain 56 unresolved opening adjacencies, 33 room-fit errors and nine isolated wall errors. Even a valid topology can miss real openings. The most direct next step is to use the correction panel on the **eight remaining review candidates**, recording edit counts, unresolved geometry and fidelity against the raster before scoring. This will distinguish cases solvable by limited input from cases where a stepped or open-plan space cannot fit a single canonical room rectangle. The reserved cohort can then evaluate a frozen workflow with automatic and assisted outcomes reported separately.

Local evidence is in `.local-review/experiments/global-delivery/`. The paired records are `baseline.json` and `report.json`. `viewer-2039/cv-pixel-topology.png` shows the automatic overlay. `viewer-8344/` contains the actual browser response, edits, metric JSON and screenshots. `07-assisted-score.json` scores the browser edits. `viewer-2148/`, `viewer-5640/`, `viewer-carpinteria-400/`, `viewer-carpinteria-480/` and `viewer-controlled/` retain the protected imports. For a scoring replay, set `PYTHONPATH` to the repository root and run `replay.py` from this evidence directory by path with the application Python and repository working directory. The argument `base` selects the previous resolver. The existing `NN-input.json` and `NN-score.json` files suffice.

## Geometry-aware development result

Commit `1abbc67` uses the published checkpoint and the existing adaptive 512/640/768 selector. The wall refinement stage measures a shared room-side face across adjacent thicknesses and connects short wall gaps with continuous raster support. Perpendicular extensions also require a direction-compatible heatmap peak. A corrected proposal must reduce topology errors, preserve opening coverage and stay close to the original room and footprint coverage. Topology distinguishes short, thin facade projections from enclosing walls and marks narrow, low-confidence room fringes as redundant when wider fitted rooms account for their area. Canonical geometry validation remains the export gate.

The comparison replayed all 60 cached model outputs for the 20 development plans. No additional network inference was needed for these comparisons. Official annotations were read to score the resulting geometry. The eight-plan independent cohort remains reserved.

| Development metric | Fixed 640 before | Fixed 640 after | Adaptive before | Adaptive after |
|---|---:|---:|---:|---:|
| Valid topology | 3/20 | 4/20 | 4/20 | 6/20 |
| Validated metric JSON | 1/4 | 2/4 | 1/4 | 2/4 |
| Wall precision / recall | 62.26% / 63.49% | 62.91% / 62.50% | 61.34% / 63.16% | 62.54% / 63.16% |
| Room precision / recall | 94.57% / 63.50% | 94.62% / 64.23% | 89.91% / 71.53% | 90.00% / 72.26% |
| Door precision / recall | 96.72% / 46.09% | 96.77% / 46.88% | 86.49% / 50.00% | 88.16% / 52.34% |
| Window precision / recall | 92.86% / 63.11% | 93.15% / 66.02% | 93.42% / 68.93% | 93.67% / 71.84% |
| Correct opening attachments | 112/124 | 115/128 | 117/135 | 123/141 |
| Isolated wall errors | 25 | 19 | 15 | 9 |
| Directionally supported orthogonal joins | 282/309 | 281/308 | 287/319 | 285/318 |
| Median cached network time per import | 2.18 s | 2.18 s | 7.21 s | 6.67 s |
| Median decoder plus candidate processing | 1.45 s | 2.03 s | 5.46 s | 5.51 s |
| Median final topology | 0.120 s | 0.169 s | 0.132 s | 0.148 s |

Object matches use IoU ≥ 0.50. Opening attachment uses matched openings with a known wall parent. The graph metric counts centerline joins supported by a nearby peak of the right direction. Its rate was approximately flat. The original network probabilities are identical in paired fixed-resolution runs. Fixed 640 wall recall fell by 0.99 percentage points. Adaptive resolution attempts fell from 54 to 51. The per-candidate refinement median was 0.330 s and the combined cached replay peaked at 345.5 MiB of process RAM. Separate cached 640 px processes for plan 5640 peaked at 269.8 MiB before and 270.3 MiB after. The live headless run on the same plan peaked at 1,148 MiB, including actual inference.

### Ablations and reconstructions

- Shared-face alignment alone restored plan 1797 and raised adaptive topology to 5/20. The observed common wall face accommodates both the exterior and interior door. The plan has no verified metric scale. Review the pixel topology overlay.
- Wall bridges alone kept adaptive topology at 4/20 and raised correct attachments from 117/135 to 121/141 in the unguarded ablation. Collinear-only bridges reached 121/139. Directional bridges reduced plan 14927's diagnostic errors from seven to five in that ablation. The final selection gate retained a subset of the proposed corrections.
- Corner and fringe handling without dense wall refinement kept adaptive topology at 4/20. On calibrated plan 5640, the original had 12 blocking diagnostics. Dense bridges reduced the count to four. Adding corner handling alone left two room errors, and adding the fringe rule alone left two wall errors. Using all three produced a validated metric plan. The headless import confirmed three rooms, nine wall segments and seven openings. All three rooms and seven openings matched the annotations at the benchmark threshold. The porch remains outside the enclosed footprint.
- Equal-weight probability fusion and cross-resolution room/opening substitution were evaluated on the 16 previously failed plans. Neither recovered a valid topology, so adaptive selection continues to choose among individual predictions.
- Headless checks confirmed metric export, 2D and Three.js rendering, and invalid-image handling for 5640 and all four protected examples. The room, wall and opening geometry of 2148, both Carpinteria ADUs and the controlled demo matched their previous exports exactly.

### Remaining work and reproducibility

The final adaptive pass still reports 60 opening-adjacency errors, 34 room-fit errors and nine isolated wall errors across the cohort. Several room polygons combine true open zones with corridors or wall fringe. A room can also be genuinely stepped while the canonical room record represents one rectangle. Keep the published checkpoint for now. The previous head-only pilot shows that selective freezing by itself does not preserve junction and opening precision. Before considering another GPU run, quantify unsupported wall boundaries separately from open-zone fitting and attachment failures. If weak model boundaries dominate a defined subset, compare a boundary-aware objective with preservation of the original junction and opening outputs. Choose training examples within the orthogonal single-level scope and retain a topology-based development gate.

Artifacts are under `.local-review/experiments/geometry-processing`. `final/production-summary.json` contains the paired metrics. `final/refined-adaptive` holds overlays and calibrated plans, `final/viewer-5640` holds the browser import, and `5640-targeted-ablation.json` records the single-case ablation. The local evaluation script can regenerate the comparisons from the original snapshots and raw cache.

```powershell
$env:PYTHONPATH = (Get-Location).Path
& .\.venv-cv\Scripts\python.exe .local-review/experiments/geometry-processing/final_replay.py
```

Regression results from the geometry change were 160 application Python tests passed with four skipped, 27 isolated CV tests passed and 17 JavaScript tests passed.

## Decision

Keep the published checkpoint as the production default. At 640 px, the fine-tuned checkpoint reduced valid topology from **3/20 to 1/20** and validated metric JSON from **1/4 to 0/4**. The four protected examples using production adaptive inference also exposed two failed exports and one lost window. The full adaptive cohort benchmark, new training and the eight-plan independent test cohort remain pending a candidate that improves the development results and preserves the protected examples.

## GPU run and provenance

- Branch `feature/computer-vision` preserves `1403d2e` and `ae3521f`. Pilot infrastructure is in `fe3e57a`. FP32 and evaluation updates are in `f136b99`.
- Colab completed two GPU smoke updates and then 192 pilot updates over two passes of the same 96 official training plans. The six screening plans are part of the frozen 20-plan official validation cohort. The reports record Python 3.12.16 and PyTorch 2.11.0+cu128. The GPU model name is absent from the exported logs.
- The checkpoint uses the pinned upstream revision and 44 channels (21 junction, 12 region, 11 icon). Training used one plan per step at 640 px, AdamW at 0.00003, and seed 20261207. Only the output projection and upsampler changed. The room loss is weighted 2×, with wall pixels and door/window icon classes also weighted 2× in their respective losses. All junction channels remained supervised.
- Development loss at initialization, epoch 1 and epoch 2 was 1.37614, 1.36101 and 1.35329. Room loss fell from 0.65234 to 0.64117. The retained epoch-2 checkpoint reloads strictly, contains finite parameters and matches the Colab history and paired report SHA-256. The stored optimizer steps took 179.3 s in total, with median 0.845 s. Peak training allocation was 443.6 MiB and peak reservation reached 1,428 MiB.
- Colab now bootstraps `python3.12-venv` when `ensurepip` is missing. The trainer uses FP32 without autocast or gradient scaling and requests deterministic algorithms with `warn_only=True`. The seed and sample ordering are reproducible. CUDA operations lacking deterministic kernels can still vary, so exact GPU reproduction and identical checkpoint bytes are not guaranteed.
- The freeze screened 90 official test SVGs and visually confirmed eight compatible plans. The official ZIP directory had no matching raster or SVG size/CRC32 signature for these eight among the other official IDs. Near-duplicates cannot be ruled out by this check. None has an independently verified metric scale. The pilot and all evaluations in this report exclude those eight plans.

## Paired development benchmark

Both archived runs used the same CUDA environment, 20 validation images, 640 px input and production reconstruction settings. SVGs were used for scoring. The paired report was regenerated locally from the archived records without repeating inference. Macros use the seven interior region classes present in the reference. Object metrics below use reconstructed geometry with IoU ≥ 0.50. Opening attachment counts matched openings with a known reference parent.

| Metric | Published | Fine-tuned |
|---|---:|---:|
| Valid topology | 3/20 | 1/20 |
| Validated metric JSON | 1/4 | 0/4 |
| Interior region macro IoU / F1 | 64.21% / 77.68% | 64.06% / 77.57% |
| Wall mask IoU / F1 | 77.93% / 87.59% | 78.09% / 87.70% |
| Door mask IoU / F1 | 66.14% / 79.62% | 67.42% / 80.54% |
| Window mask IoU / F1 | 76.46% / 86.66% | 74.59% / 85.45% |
| Junction precision / recall / F1 | 61.04% / 72.97% / 66.47% | 55.86% / 73.80% / 63.59% |
| Room object precision / recall | 94.57% / 63.50% | 94.38% / 61.31% |
| Wall object precision / recall | 62.26% / 63.49% | 59.21% / 64.47% |
| Door object precision / recall | 96.72% / 46.09% | 96.49% / 42.97% |
| Window object precision / recall | 92.86% / 63.11% | 81.16% / 54.37% |
| Correct opening attachment | 112/124 | 103/111 |
| Median inference / polygon decode / topology | 0.230 / 0.985 / 0.059 s | 0.232 / 1.049 / 0.064 s |
| Peak process RSS / CUDA allocation | 1,364.6 / 333.0 MiB | 1,330.1 / 333.0 MiB |

The candidate retains plan 14887 and loses 2148 and 6320. The larger attachment percentage among matched openings (92.8% versus 90.3%) accompanies nine fewer correct attachments. The published adaptive development baseline remains 4/20, and the SVG oracle remains 19/20 from the earlier diagnostic.

Wall-mask recall rose from 87.56% to 90.71% and precision fell from 87.63% to 84.88%. The decoder proposed 543 wall polygons, up from 507. Isolated wall errors rose from 25 across six plans to 47 across eleven plans. Window matches fell from 89 to 81 at decoding and from 65 to 56 after topology. Door-mask gains also did not carry through to placed openings. Room fitting, wall continuity and opening attachment remain important bottlenecks. Additional epochs or a larger cohort under the same loss mix are unsupported by these results. A future pilot should first test whether less wall-class weighting preserves precision and whether opening and junction performance can be protected under a paired topology-based development gate.

## Protected viewer regressions

The candidate ran through the browser importer with the production resolution selector, the established input rasters and the original scale references. Browser screenshots were captured headlessly. Both candidate plans that exported also passed the shared completed-geometry validator.

| Case | Published viewer result | Fine-tuned result |
|---|---|---|
| CubiCasa5K 2148 | Valid, 4 rooms, 10 walls, 11 openings | Metric export refused. Irregular room fit and two uncertain opening attachments. |
| Carpinteria 400 sq ft | Valid, 3 rooms, 8 walls, 10 openings | Metric export refused. Two room-fit errors, three isolated segments and an uncertain opening attachment. |
| Carpinteria 480 sq ft | Valid, 4 rooms, 10 walls, 9 openings | Valid, 4 rooms, 10 walls, 8 openings. The 2D and Three.js views retain the layout. The upper-left exterior window is missing. |
| Controlled demo | Valid, 2 rooms, 5 walls, 4 openings | Valid with the same counts. Both views preserve the two-room layout, two doors and two windows. |

Regression suites passed with 155 application Python tests (4 skipped), 22 isolated CV tests and 17 JavaScript tests. The browser checks also verified that a corrupt image leaves the displayed plan intact on both successful imports. No 3D or production inference code changed.

## Artifacts and resume

- Downloaded archive: `C:/Users/ouass/Downloads/cubicasa-pilot-results.zip`, CRC-verified and SHA-256 `827106ff979249a67b84f42b2144da2cd20a77cc09b9f50dc2330e99b59c03f1`.
- Extracted archive: `.local-review/experiments/training-pilot/colab-results`. The pilot weights are in `pilot/candidate.pkl` with SHA-256 `73601395bd2826436ca35f4c22b45b0ba225d94f1545c4ecead55ad2860490d2`. The same folder contains `resume.pt`, `history.json` and `losses.png`. Per-case reports and overlays are in `dev-640`.
- Local additions: `paired-fixed640.json`, `viewer-candidate/`, and the regression logs in `.local-review/experiments/training-pilot`. The original defaults to `.local-review/model_best_val_loss_var.pkl`.
- The training and evaluation configuration is `docs/cubicasa-pilot.json`. The updated notebook is `docs/cubicasa_pilot_colab.ipynb`. Colab runtime 2026.07 supplies Python 3.12. The notebook resumes from an existing output directory on a compatible CUDA runtime. Independent scoring requires a recorded development decision with the selected checkpoint, protocol digest and inference mode.

```powershell
$cv = '.\.venv-cv\Scripts\python.exe'
$e = '.local-review/experiments'
$p = "$e/training-pilot"
& $cv -m scripts.cubicasa_pilot_eval "$e/dataset" docs/cubicasa-pilot.json "$p/colab-results/dev-640" "$p/colab-results/pilot/candidate.pkl" --reports-only --comparison "$p/paired-fixed640.json"
& $cv -m scripts.cubicasa_pilot_bundle .local-review/cubicasa-pilot.zip --dataset "$e/dataset"
```
