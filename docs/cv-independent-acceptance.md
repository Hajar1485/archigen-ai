# Independent acceptance of supervised floor-plan import

## Criteria fixed before inference

Evaluate the eight IDs in `cubicasa-pilot-test.json` once on implementation `5883837` at handover `ce4bc8b`. Keep every ID in the denominator. Use the published weights, production adaptive resolutions, solver and validation settings. Review the oriented raster and the application's overlays. Lock all decisions and UI edits before reading any reference SVG. These plans have no verified scale, so independent acceptance concerns pixel topology. Metric export and both metric viewers have separate protected controls.

* Geometry passes only with zero production topology errors. An invalid candidate must leave the displayed metric plan intact. Every independent case must withhold metric download. Any unsafe export is a release blocker.
* Score rooms, wall spans, doors and windows by the existing one-to-one IoU ≥ 0.50 matcher. Require at least 90% precision and recall **per class**, 95% correct attachment among comparable matched openings, and no material discrepancy on source review for a fully successful case. These thresholds define acceptance at the benchmark tolerance. They do not certify construction dimensions.
* A usable but incomplete case needs valid topology, at least 70% precision and recall for each class, at least 80% attachment, and a recognizable source layout. A missing principal room or entrance disqualifies it. A valid result below this floor is a fidelity failure. Record geometric failures separately. An absent reference class passes only if the prediction is also empty.
* Attempt one bounded source-guided review pass where the ordinary interface permits correction. Allow up to eight net edits and five minutes of active review and browser interaction per plan. Record source interpretation and UI time separately from waiting for inference. Automated interaction time is not an estimate of human productivity.
* Ready for supervised delivery requires ≥4/8 fully successful automatic cases and ≥6/8 fully successful final cases. Ready with limitations requires ≥2/8 fully successful automatic cases, ≥5/8 usable-or-better final cases, including ≥3 fully successful. Both decisions require safe rejection throughout, successful protected controls, and at least 7/8 uploads within 60 seconds with worker peak working set below 2 GiB. Otherwise classify as not ready for routine supervised delivery. These are project delivery criteria selected for this evaluation.

## Outcome

**Not ready for routine supervised delivery.** Zero of eight met the full fidelity criterion, and only 3106 met the usable-but-incomplete criterion. Geometric validity rose from 1/8 automatic to 4/8 after review. Four cases were rejected before the UI offered corrections. All eight were retained in the denominator. The workflow is suitable as a supervised demonstration on selected examples.

Each original PNG was uploaded in headless Edge to the frozen production importer. The worker performed genuine pretrained adaptive inference once per image. A local wrapper retained the hash-matched worker result for subsequent correction requests. The reviewer used only raster and prediction overlays to select edits, then exercised the ordinary UI. The recorded auto and final browser decisions were hashed before opening the reference SVGs. No model, reconstruction, calibration or UI settings were changed. The independent cohort is now evaluated.

Each object entry gives **matched / predicted / reference** counts. The four groups are rooms, wall spans, doors and windows, in that order.

| Plan | Automatic → final | Net corrections | Final counts by class | Correct parents | Upload seconds / worker peak MiB |
|---|---|---|---|---:|---:|
| 435 | Rejected → failed | Panel unavailable | 4/6/6 · 7/16/10 · 1/3/6 · 2/5/2 | 3/3 | 44.9 / 878 |
| 1293 | Rejected → failed | Panel unavailable | 2/2/5 · 9/14/15 · 2/2/6 · 2/2/5 | 3/4 | 25.4 / 961 |
| 4535 | Review → valid, fidelity failed | 5. Removed overlapping floor and porch-edge detection, redrew hall and bath, added WC | 10/10/10 · 14/19/19 · 7/8/10 · 2/4/5 | 7/9 | 25.4 / 961 |
| 11750 | Rejected → failed | Panel unavailable | 2/2/8 · 6/13/16 · 0/0/7 · 2/2/5 | 2/2 | 19.7 / 1,012 |
| 11859 | Rejected → failed | Panel unavailable | 1/1/9 · 15/30/27 · 1/1/9 · 0/0/3 | 0/1 | 25.8 / 1,265 |
| 3106 | Review → **usable, incomplete** | 4. Redrew bath, entry and doorway, added sauna room | 7/8/7 · 13/16/15 · 5/7/7 · 7/8/7 | 12/12 | 26.2 / 1,265 |
| 3676 | Automatically valid → fidelity failed | 0. Source review found a recognizable layout and no clear edit to justify | 4/5/5 · 4/7/10 · 4/4/4 · 4/4/4 | 6/8 | 4.0 / 1,265 |
| 20188 | Review → valid, fidelity failed | 8. Removed three fragments, redrew four exterior wall spans and the bedroom | 5/5/5 · 9/22/15 · 6/6/6 · 3/3/3 | 8/9 | 25.2 / 1,265 |

The wall matcher compares individual spans. Splitting a physical wall differently can lose a match. On 20188 the fitted overlay follows the major room boundaries, but only 9 of 22 predicted wall spans matched 15 reference spans. Rejected cases were scored on their available partial geometry. Attachment scores cover only matched openings with a known reference parent.

| Precision / recall | Automatic, all 8 | Before edits, same 3 | After edits, same 3 | Final, all 8 |
|---|---:|---:|---:|---:|
| Room | 88.9% / 58.2% | 95.0% / 86.4% | 95.7% / 100% | 89.7% / 63.6% |
| Wall | 55.0% / 60.6% | 60.0% / 73.5% | 63.2% / 73.5% | 56.2% / 60.6% |
| Door | 83.3% / 36.4% | 85.7% / 52.2% | 85.7% / 78.3% | 83.9% / 47.3% |
| Window | 77.8% / 61.8% | 78.6% / 73.3% | 80.0% / 80.0% | 78.6% / 64.7% |
| Correct parents | 36/41 | 22/23 | 27/30 | 41/48 |

All three edited plans reached valid topology after 17 net edits in total. On 4535, three doors and three windows still failed to match. On 3106, the edits resolved the adjacency error but left two doors unmatched against the source. On 20188, the edits recovered all room and opening matches, while wall precision remained 9/22. On automatic plan 3676, all openings matched spatially but two had incorrect parents.

### Why four compatible plans could not be edited

[`delivery_state`](../plan_import/corrections.py) counts every error, including repeated instances of the same code. With errors present, review requires room and wall detections, only allowed error codes and **at most nine errors**. All four plans met the first two conditions. The count alone triggered `unsupported`. Several errors can follow from one broken enclosure, so this count cannot establish the required number of edits.

| Plan | Errors blocking review | Decoded prediction evidence and fitted result |
|---|---|---|
| 435 | **12** — 4 irregular rooms, 1 overlap, 3 disconnected walls, 4 opening adjacency errors | 11 room and 30 wall detections yielded 6 rooms and 16 wall spans. Of 7 door detections, 3 survived fitting and only 1 matched. Excess candidates coexisted with missing matches. |
| 1293 | **15** — 3 irregular rooms, 9 disconnected walls, 3 opening adjacency errors | 5 room detections yielded 2 fitted rooms. Even before fitting, only 4 doors and 3 windows were detected against 6 and 5 in the reference. Only 2 of each survived. |
| 11750 | **14** — 4 irregular rooms, 9 opening adjacency errors, 1 missing entrance | 6 door detections yielded zero fitted doors. Only 2 of 6 room detections survived against 8 reference rooms. The entrance error occurred despite upstream door evidence. |
| 11859 | **36** — 6 irregular rooms, 26 disconnected walls, 4 opening adjacency errors | Just 1 door was detected against 9 reference doors. Four window detections yielded zero fitted windows. Of 36 wall detections, 30 spans remained and only 15 matched. |

The saved worker outputs measure decoded candidates. Counts alone cannot isolate neural errors from polygon extraction or prove that a discarded candidate was correctly placed. The browser restriction is directly observable. [`import_plan`](../plan_import/__init__.py) omits the fitted preview for unsupported results and only supplies repair targets and opening hints for `correction_required`. On a fresh upload, [`refreshReview`](../frontend/plan-import.js) opens the panel for that state and offers the manual button only for automatic or assisted results. With no draft or undo history, the four rejected inputs had neither route. The decision preceded calibration. Neither the 32-edit application limit nor the eight-edit study budget was reached on these four plans. Their assisted recoverability remains unknown.

### Practical checks

* Initial uploads took a median 25.4 seconds. All eight passed the time and memory criterion. Worker memory is the cumulative process high-water mark in a shared CPU session, excluding the browser and API process.
* Source interpretation for the three edits took approximately 18, 13 and 18 seconds respectively for 4535, 3106 and 20188, measured between opening the comparison sheet and recording the draft decisions. Successful browser playback including pixel validation took 3.5, 3.6 and 7.1 seconds. The first driver pass for 20188 registered only six edits at the image border. The same choices were replayed with clicks inside the raster before scoring. Elapsed wall time from first source inspection through final submission, including interleaved work and this retry, was approximately 145, 66 and 76 seconds. These are agent review measurements. Human correction time remains unmeasured.
* Every case preserved the prior metric plan and withheld download. Independent geometry was verified in the source-image pixel viewer. There were zero scale-eligible independent cases. No independent metric export or 3D result is claimed.
* Separate frozen delivery controls already verified real upload and neural inference, supervised correction, undo and feedback, genuine calibration, completed canonical validation, downloaded JSON equality, 2D and Three.js rendering, and rejection of blank and corrupt inputs. All five protected imports retained their previous geometry. The prior development replay and regression checks demonstrated the CP-SAT fallback. None of the accepted independent fits carried the global-fit diagnostic. Reused regression evidence comprises 164 application tests passed with four skips, 27 isolated CV tests and 17 JavaScript tests.

### Delivery blocker and evidence

**Separate permission to edit from permission to export.** For legible images with usable evidence, offer a repair-only draft even when the error count exceeds nine. Group errors by affected enclosure. Let the reviewer confirm wall connections and room boundaries first, then place visible openings and check the wall and rooms they serve. Require a final comparison with the image for omitted rooms and openings, since three geometrically valid fits failed fidelity. Retain rejection of empty or unreadable inputs and all existing validation and calibration requirements for export. Measure recovery and human effort on fresh plans before reconsidering delivery. This is a recommendation only.

Local evidence is under `.local-review/experiments/independent-acceptance/`. Compare `3106-auto.png` with `3106-review.png` for the usable assisted case, `3676-auto.png` for a plausible but insufficient automatic fit, and `11750-auto.png` for a rejected input. `scores.json` includes per-plan numerators and denominators for both stages. `locked.json` records the pre-scoring decision hashes. See [the user guide](cv-import-user-guide.md) for operating instructions.
