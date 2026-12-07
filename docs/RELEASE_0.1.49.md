# Release 0.1.49 — the person's translation is never lost

Owner request relayed by Brain after the 0.1.48 finding. Task `release-0.1.49`, exact `RELEASE_RUN/candidate-0.1.49`.

## Defect (reproduced before the fix)
Extracting again into the same output, including "Xuất danh sách câu để xem" without the Ren'Py tool, replaced a translated `translation.csv` with an untranslated one: no question, no copy. A full disk part-way through publishing could also leave it replaced.

## Changes
- **View-only export** goes to `<output>/danh_sach_de_xem/<date-time>/` (with `danh_sach_cau_de_xem.csv`); the package's CSV, status and step state are not touched.
- **Dated copy before any rewrite** (worker layer, so every route is covered): `<output>/ban_sao_ban_dich/<date-time>/` holds the CSV and its companions. Copies are never overwritten or removed. If the copy cannot be made and verified, nothing is written.
- **Question first:** extracting again over a translated CSV asks; the default button is "Không". The result names the folder of the copy.
- **Failure keeps the old files:** the old CSV and manifest are held by hard link until publishing succeeds and are put back otherwise; cancel leaves the package untouched.

## Routes reviewed for losing translated or hand-edited text
| Route | Before | Now |
| --- | --- | --- |
| Lấy text again / another game into the same output | replaced, no copy | question + dated copy |
| View-only export | replaced, no copy | separate folder |
| Dịch tự động / Dịch lại (with overwrite) and the automatic removal of technical rows | one rolling `.prev`, overwritten each run | dated copy first |
| Re-translate selected rows | same | dated copy first |
| Import an older translation; import a cloud repair over an existing CSV | no durable copy | dated copy first |
| Tạo bản Việt hóa | does not write the CSV | unchanged |
| Dịch ảnh | does not write the CSV; manual image review is saved in its own folder; a new extraction resets the image index | image index is part of the dated copy |
| Sửa bản dịch (save, delete rows) | the person's own explicit action, revision-checked | unchanged |
