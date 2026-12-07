# CubiCasa5K fine-tuning pilot

## Current state

- Starting point: local `feature/computer-vision` at `ae3521f`, including `1403d2e`.
- The established 20-plan official validation cohort remains the development benchmark. The prior adaptive run reconstructed 4/20 plans and the SVG oracle reconstructed 19/20.
- The manifests are frozen. The pilot samples 96 official train IDs with seed 20261207 and screens on six predetermined official validation IDs. Of 90 SVGs from the official test split, eight passed scope screening and were visually confirmed. Zero have an independently verified metric reference. Suite training and development membership excludes all eight.
- The official ZIP directory gives no exact duplicate of the eight test rasters or SVG member signatures (file size and CRC32) among the 5,000 official IDs. This check cannot rule out cropped or redrawn copies. Upstream selects the original weight file on its validation split, so the 20-plan development cohort is unsuitable for a new held-out claim.
- The original checkpoint in `.local-review/model_best_val_loss_var.pkl` remains the production default. Store dataset files, logs and checkpoints under ignored `.local-review/`.
- Colab homepage opened in the existing Chrome profile. A GPU runtime is pending. Local PyTorch 2.8.0+cpu has no CUDA.
- The first two official training pairs completed a CPU smoke run at 640 px. Both optimizer updates changed the pretrained head. Batch gradient norms were 1.788 and 0.888. Mean losses (total, room, icon, junction) were 1.21469, 0.55318, 0.10702 and 0.00131. Strict model-state reload succeeded. The smoke checkpoint is a workflow artifact.
- All 96 official training pairs have been downloaded. The approximately 44 MB local Colab upload bundle includes cached train/development pairs and whitelisted Python source. The test raster files and all weights are excluded.
- The pilot has a 192-update ceiling, one-plan batches, AdamW at 0.00003, CUDA FP16 with gradient scaling, checkpointing every 24 updates and at epoch boundaries, and patience of one development epoch. Only the final projection and upsampler learn. Room loss receives 2× weight plus 2× wall-class weight, door/window icon classes receive 2× weight, and all junction channels remain supervised.
- Local checks passed: 154 application Python tests (4 skipped), 21 isolated CV tests, and 17 JavaScript tests. Notebook code parses, and the upload bundle passes its ZIP CRC check.
- The prepared notebook was uploaded to Colab. Run all was requested and the notebook reported runtime allocation. The GPU device name and first cell output are pending.

## Resume

Use the local `.venv-cv` Python. Dataset root is `.local-review/experiments/dataset`. The pilot protocol is `docs/cubicasa-pilot.json`. Use `--resume` on the same output directory after an interruption.

```powershell
$cv = '.\.venv-cv\Scripts\python.exe'
$e = '.local-review/experiments'
& $cv -m plan_import.train_pilot "$e/dataset" docs/cubicasa-pilot.json "$e/training-pilot/cpu-smoke" --smoke --resume
& $cv -m scripts.cubicasa_pilot_bundle .local-review/cubicasa-pilot.zip --dataset "$e/dataset"
```

Open `docs/cubicasa_pilot_colab.ipynb` in the Colab Python 3.12 GPU runtime and run all cells. Upload the bundle when prompted. The notebook runs the GPU smoke test, resumes or trains the pilot, plots its losses, runs the paired development benchmark at 640 px and downloads the results. It uses the already-mounted Drive folder if present. Independent evaluation requires a separate recorded decision with the selected candidate digest and inference mode.
