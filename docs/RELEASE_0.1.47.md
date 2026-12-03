# Release 0.1.47 — the eight items of the outside UX review of 0.1.46

Owner request 2026-12-03 (relayed by Brain). Task `release-0.1.47`, exact `RELEASE_RUN/candidate-0.1.47`, 8 GiB temporary allocation. No extraction, translation, schema or patch-content change.

## Changes
1. **Ren'Py tool state:** until 0.1.46 only the Settings resource check set the "tool ready" flag, so a machine that had the tool was told it was missing. The app now asks at startup and whenever a Ren'Py game is chosen (`vntext.renpy_status_cli`, a separate read-only process); while unknown it says "Đang kiểm tra" and claims neither. Setup's resource step names each missing component and the feature lost, keeps Retry / Skip, says "trạng thái GIỚI HẠN" when skipped, and its download progress label now matches the worker's step name.
2. **Main action always visible:** a footer under the scrolling page holds the primary actions of Lấy text and Tạo bản Việt hóa.
3. **Missing tool:** primary "Chuẩn bị công cụ Ren'Py", "Chọn công cụ đã có" beside it, secondary "Xuất danh sách câu để xem" with the note that the file is not used for translating or patching.
4. **Sidebar:** no check marks.
5. **Advanced options expander:** themed template (readable in dark; hover, pressed, keyboard focus).
6. **Log toolbar:** actions wrap onto their own line.
7. **Install dialog:** a wrong folder names the missing parts and how to choose the root; after install it reads "Đã cài và kiểm tra tệp"; "Về bản gốc sạch" moved out of the footer with its effect written next to it.
8. **After building:** one primary "Cài trong VNText", "Mở thư mục bản Việt hóa" beside it, "Tạo lại gói" secondary; the instructions no longer contradict the toast.
