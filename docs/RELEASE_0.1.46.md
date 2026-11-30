# Release 0.1.46 — a game font without Vietnamese letters no longer stops the patch; the 17-minute archive re-hash is gone

Source: a real bug package from app 0.1.45 (anonymous report, structure only): a Ren'Py game whose scripts and fonts live in one 3.4 GB RPA archive; the patch ran ~17 minutes and then stopped with "Selected font lacks translated glyphs". Task `release-0.1.46`, exact `RELEASE_RUN/candidate-0.1.46`, 8 GiB temporary allocation.

## Changes
- **Font without Vietnamese letters (the failure):** the patch now uses the bundled DejaVu Sans for the whole text (never a letter-by-letter mix) when the selected font lacks Vietnamese letters, also when the game already carries an earlier VNText overlay (that case used to stop; its generated head is replaced as a whole). The bundled font is used only after its cmap is checked to cover every needed character. `bao_cao_viet_hoa.txt/.json` and the patch result say so in plain words ("Đã thay phông vì phông bạn chọn thiếu chữ Việt ... Phông game không bị sửa"; no file name in the text). If no safe replacement exists the message is plain Vietnamese (the word "glyph" stays only in a bracketed technical tail).
- **Font checked first:** a chosen font is opened and checked against the translated text before any archive work; an unreadable font stops the run at once, and `font_preflight.json` records `early_check` (missing count, seconds, whether the bundled font will be used).
- **Why 17 minutes:** the patch opens a game archive in "strict" mode, which re-hashed the WHOLE container after every member read; font support and the font inventory read every font and script member (about 120 reads), several times. Measured on a synthetic 1.5 GB archive: one font-support pass 190.5 s before, 1.0 s now (a 3.5 GB archive: several minutes per pass, ~17 minutes in total). Batch readers now pass `defer_proof=True` (size and time still checked per read) and finish with one full-file proof; the source-script reads are covered by the existing full-file identity proof that follows them. Default strict reads still prove the file on every read.

## Recorded, not changed
The 6 blocked rows of that package (5 `review_only`: static screen strings not yet proven to have a safe write route; 1 `retranslate_blocked`: the machine translation could not translate it) are working as designed; no safe, evidence-backed fix was found, so nothing was guessed.

## Tests
`tests/unit/test_renpy_font_fallback_0146.py` (lacking font → bundled font and report line; complete font unchanged; unreadable font stops before the archive is opened; per-read hash vs batch proof, and a changed archive is caught by the final proof), the updated `test_renpy_glyph_fallback` (an existing overlay no longer blocks the fallback).
