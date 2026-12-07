# Release 0.1.48 — a stale "Tiếp: Dịch" button no longer competes with the page's main action

Owner request 2026-12-07 (relayed by Brain), from the 0.1.47 screenshot of the missing-tool case. Task `release-0.1.48`, exact `RELEASE_RUN/candidate-0.1.48`.

## Cause
"Tiếp" followed only "the output folder holds a complete translation.csv". Nothing said which game that package came from, and the button did not look at what the page itself was asking for.

## Changes
- The extraction writes `source_path` (the selected source) into `extract_status.json` (additive field; CSV and manifest unchanged).
- "Tiếp" (Lấy text, Dịch tự động, Sửa bản dịch) is offered only when the package was extracted from the source selected now; a picked CSV that is not that package's translation.csv offers none; on Lấy text it is hidden while the Ren'Py tool is being checked or is missing.
- One main action per page: when "Tiếp" is shown, the page's own run button becomes secondary ("Lấy lại text", "Dịch lại").

Packages made before 0.1.48 do not record their source, so they show no "Tiếp" until text is extracted again; the sidebar works as before.

## Published
Tag `v0.1.48` = `373abd1da38db6786eb9dce8ab8b658bd6460559`; Setup sha256 `9f0e8bd6e40d8ef334c18368cbf59fb9b27c6cecb7f4050de99bc7467f472432`; GitHub digests of the 5 assets equal the local files; update 0.1.47→0.1.48 read-back: 7346 files, 0 mismatches. Checked on the packaged app: the buttons visible before extraction, after extraction, after translation, with another game, with the tool missing and after the view-only export. Known and NOT fixed (older behaviour): extracting again into the same output, including the view-only export, overwrites a translated translation.csv without asking and keeps no copy of it.
