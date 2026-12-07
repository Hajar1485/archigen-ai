# CubiCasa5K fine-tuning pilot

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
