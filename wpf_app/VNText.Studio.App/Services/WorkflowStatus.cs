using System.IO;
using System.Text;
using System.Text.Json;

namespace VNText.Studio.App.Services;

public sealed record WorkflowSnapshot(
    string Current,
    string ExtractState,
    string TranslateState,
    string PatchState,
    string StepStatusLine,
    string HeroTitle,
    string HeroHint,
    string HeroActionLabel,
    bool HasExtract,
    bool HasTranslations,
    bool TranslateComplete,
    bool ReadyForPatch,
    bool ExtractSourceMatches = false);

public sealed record TranslateProgress(
    bool HasTranslations,
    bool IsComplete,
    int Pending,
    int ReviewOnly,
    int Blocked,
    bool StatusKnown);

public static class WorkflowStatus
{
    public static WorkflowSnapshot Evaluate(string inputPath, string outputPath, bool patchArtifactCurrent = true)
    {
        var hasGame = !string.IsNullOrWhiteSpace(inputPath);
        var package = ResolvePackageDir(outputPath);
        var csvPath = Path.Combine(package, "translation.csv");
        var manifestPath = Path.Combine(package, "manifest.json");
        var patchDir = Path.Combine(package, "Patch_Viet_Hoa");

        var hasExtract = File.Exists(csvPath) && File.Exists(manifestPath) && ExtractionComplete(package);
        var translateProgress = hasExtract
            ? EvaluateTranslateProgress(package)
            : new TranslateProgress(false, false, 0, 0, 0, false);
        var hasTranslate = translateProgress.HasTranslations;
        var translateComplete = translateProgress.IsComplete;
        // A non-empty Patch folder is only an artifact; it counts as this package patch only while no later CSV save made it older than the CSV.
        var hasPatch = patchArtifactCurrent && Directory.Exists(patchDir) && Directory.EnumerateFileSystemEntries(patchDir).Any();
        var readyForPatch = hasExtract && hasTranslate;

        var extractState = hasExtract ? WorkflowStepState.Done : WorkflowStepState.Pending;
        var translateState = translateComplete
            ? WorkflowStepState.Done
            : hasTranslate
                ? WorkflowStepState.Current
                : WorkflowStepState.Pending;
        var patchState = hasPatch ? WorkflowStepState.Done : WorkflowStepState.Pending;

        string current;
        if (!hasGame || !hasExtract)
        {
            current = "extract";
            extractState = WorkflowStepState.Current;
        }
        else if (!translateComplete)
        {
            current = "translate";
            translateState = WorkflowStepState.Current;
        }
        else if (!hasPatch)
        {
            current = "patch";
            patchState = WorkflowStepState.Current;
        }
        else
        {
            current = "done";
        }

        var stepLine = BuildStepStatusLine(
            current,
            hasGame,
            hasExtract,
            hasTranslate,
            translateComplete,
            translateProgress.Pending,
            translateProgress.ReviewOnly,
            hasPatch,
            translateProgress.Blocked,
            translateProgress.StatusKnown);
        var hero = BuildHero(current, hasGame);

        return new WorkflowSnapshot(
            current,
            extractState,
            translateState,
            patchState,
            stepLine,
            hero.Title,
            hero.Hint,
            hero.Action,
            hasExtract,
            hasTranslate,
            translateComplete,
            readyForPatch,
            hasGame && hasExtract && SourceMatches(package, inputPath));
    }

    /// <summary>True only when the package says it was extracted from the selected source.  Unknown (older packages) is not a match.</summary>
    internal static bool SourceMatches(string packageDir, string inputPath)
    {
        try
        {
            using var doc = JsonDocument.Parse(File.ReadAllText(Path.Combine(packageDir, "extract_status.json")));
            if (!doc.RootElement.TryGetProperty("source_path", out var recorded) || recorded.GetString() is not { Length: > 0 } source) return false;
            static string Normal(string value) => Path.TrimEndingDirectorySeparator(Path.GetFullPath(value.Trim().Trim('"')));
            return string.Equals(Normal(source), Normal(inputPath), StringComparison.OrdinalIgnoreCase);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException or ArgumentException or NotSupportedException or InvalidOperationException) { return false; }
    }

    private static bool ExtractionComplete(string packageDir)
    {
        var path = Path.Combine(packageDir, "extract_status.json");
        if (!File.Exists(path)) return true; // Legacy packages retain their existing workflow.
        try
        {
            using var doc = JsonDocument.Parse(File.ReadAllText(path));
            var status = doc.RootElement;
            var ready = status.GetProperty("main").GetInt32() > 0
                && status.GetProperty("errors").GetInt32() == 0;
            if (!ready) return false;
            var review = status.GetProperty("review").GetInt32();
            if (review != 0 && !(status.GetProperty("complete").GetBoolean() == false && ScopedPatchEligible(status))) return false;
            if (status.GetProperty("complete").GetBoolean() && status.GetProperty("status").GetString() == "COMPLETE") return true;
            return ScopedPatchEligible(status);
        }
        catch { return false; }
    }

    // Owner decision (2026-11-02): a PARTIAL extraction whose only open items are the expected static limitations may patch its verified MAIN subset
    // (mirror of vntext.patch_gate.scoped_patch_eligible; the Python gate stays the authority).
    private static bool ScopedPatchEligible(JsonElement status)
    {
        if (status.GetProperty("status").GetString() != "PARTIAL" || status.GetProperty("complete").GetBoolean()) return false;
        if (!status.TryGetProperty("patch_scope", out var scope) || scope.GetString() != "VERIFIED_MAIN_SUBSET") return false;
        if (!status.TryGetProperty("native_accounting_complete", out var accounted) || accounted.ValueKind != JsonValueKind.True) return false;
        var unpromoted = 0;
        if (!status.TryGetProperty("limitations", out var limits) || limits.ValueKind != JsonValueKind.Array || limits.GetArrayLength() == 0) return false;
        foreach (var item in limits.EnumerateArray())
        {
            var code = item.TryGetProperty("code", out var c) ? c.GetString() : null;
            if (code != "RUNTIME_DYNAMIC_UNRESOLVED" && code != "ARCHIVE_SOURCE_RUNTIME_UNPROVEN" && code != "REVIEW_SCREEN_CANDIDATES_UNPROMOTED") return false;
            if (code == "REVIEW_SCREEN_CANDIDATES_UNPROMOTED" && item.TryGetProperty("count", out var n) && n.ValueKind == JsonValueKind.Number) unpromoted += n.GetInt32();
        }
        return status.GetProperty("review").GetInt32() == unpromoted;
    }

    /// <summary>
    /// True only when extract_status.json proves a scoped (VERIFIED_MAIN_SUBSET) extraction with complete accounting and no errors, its review count equals
    /// the unpromoted review-screen limitation AND the review_only.csv ledger AND the translate status, and every MAIN row of the current CSV is translated.
    /// </summary>
    private static bool ScopedReviewExcluded(string packageDir, string csvPath, int reviewOnly, int translatedByStatus)
    {
        try
        {
            var statusPath = Path.Combine(packageDir, "extract_status.json");
            if (!File.Exists(statusPath)) return false;
            using var doc = JsonDocument.Parse(File.ReadAllText(statusPath));
            var status = doc.RootElement;
            if (!ScopedPatchEligible(status)) return false;
            var main = status.GetProperty("main").GetInt32();
            if (main <= 0 || status.GetProperty("errors").GetInt32() != 0 || status.GetProperty("review").GetInt32() != reviewOnly) return false;
            if (CountCsvDataRows(Path.Combine(packageDir, "review_only.csv")) != reviewOnly) return false;
            var counts = CountCsvTranslations(csvPath);
            return counts.Total == main && counts.Translated == main && translatedByStatus == main;
        }
        catch { return false; }
    }

    public static TranslateProgress EvaluateTranslateProgress(string packageDir)
    {
        var csvPath = Path.Combine(packageDir, "translation.csv");
        var statusPath = Path.Combine(packageDir, ".mt", "translate_status.json");
        if (File.Exists(statusPath))
        {
            try
            {
                using var doc = JsonDocument.Parse(File.ReadAllText(statusPath));
                var root = doc.RootElement;
                var pending = root.TryGetProperty("pending", out var pendingEl) ? pendingEl.GetInt32() : 0;
                var reviewOnly = root.TryGetProperty("review_only", out var reviewEl) ? reviewEl.GetInt32() : 0;
                var blocked = root.TryGetProperty("blocked", out var blockedEl) ? blockedEl.GetInt32() : 0;
                var complete = root.TryGetProperty("complete", out var completeEl)
                    && completeEl.GetBoolean()
                    && pending == 0
                    && reviewOnly == 0
                    && blocked == 0;
                var translated = root.TryGetProperty("translated", out var trEl) ? trEl.GetInt32() : 0;
                // Native finding (0.1.17): a verified MAIN subset whose only open rows are the extractor's own unpromoted review screens is
                // translated completely; those rows stay excluded and coverage stays PARTIAL.  Everything else keeps failing closed.
                if (!complete && pending == 0 && blocked == 0 && reviewOnly > 0 && ScopedReviewExcluded(packageDir, csvPath, reviewOnly, translated))
                    complete = true;
                // Prefer status counts — avoid full CSV scan on large Unity packages (UI hang).
                var hasTranslations = translated > 0;
                return new TranslateProgress(hasTranslations, complete, pending, reviewOnly, blocked, true);
            }
            catch
            {
                /* fall through */
            }
        }

        var translationCounts = CountCsvTranslations(csvPath);
        var hasTranslationsFallback = translationCounts.Translated > 0;
        var reviewFallback = CountCsvDataRows(Path.Combine(packageDir, "review_only.csv"));
        var pendingFallback = Math.Max(0, translationCounts.Total - translationCounts.Translated);
        // CSV cells and the review ledger cannot prove package-wide blocked state.
        // Missing or corrupt status is therefore unknown and never complete.
        return new TranslateProgress(hasTranslationsFallback, false, pendingFallback, reviewFallback, 0, false);
    }

    public static string BuildStepStatusLine(
        string current,
        bool hasGame,
        bool hasExtract,
        bool hasTranslate,
        bool translateComplete,
        int pending,
        int reviewOnly,
        bool hasPatch,
        int blocked = 0,
        bool statusKnown = true)
    {
        if (!hasGame)
            return "Chọn game — chưa chọn thư mục game";

        if (current == "translate" && hasTranslate && !translateComplete && !statusKnown)
        {
            return UiText.Compose("Chưa xác minh được trạng thái dịch — ", PlainLanguage.CountsPhrase(pending, reviewOnly, 0), "; chưa thể đưa vào bản Việt hóa");
        }

        if (current == "translate" && hasTranslate && !translateComplete)
        {
            return UiText.Compose("Dịch một phần — ", PlainLanguage.CountsPhrase(pending, reviewOnly, blocked));
        }

        return current switch
        {
            "extract" when !hasExtract => "Lấy text — chưa có tệp bản dịch",
            "translate" => "Dịch tự động — cần bản dịch trong tệp bản dịch",
            "patch" when !hasTranslate => "Tạo bản Việt hóa — tệp bản dịch cần có bản dịch",
            "patch" => "Tạo bản Việt hóa — đóng gói bản dịch",
            "done" => "Hoàn tất — gói dịch và bản Việt hóa đã sẵn sàng",
            _ => "Lấy text",
        };
    }

    private static (string Title, string Hint, string Action) BuildHero(string current, bool hasGame)
    {
        return current switch
        {
            "translate" => (
                "Dịch tự động",
                "Dịch Anh → Việt trên máy (dùng translation.csv).",
                "Dịch tự động"),
            "patch" => (
                "Tạo bản Việt hóa",
                "Đóng gói bản dịch thành bản Việt hóa cài vào game.",
                "Tạo bản Việt hóa"),
            "done" => (
                "Workflow hoàn tất",
                "Gói dịch và bản Việt hóa đã sẵn sàng. Có thể chạy lại bất kỳ bước nào.",
                "Tạo bản Việt hóa"),
            _ when !hasGame => (
                "Chọn thư mục game",
                "Chọn game bên dưới, rồi bấm «Lấy text» để xuất CSV.",
                "Lấy text"),
            _ => (
                "Lấy text từ game",
                "Chọn game bên dưới, rồi bấm «Lấy text» để xuất CSV.",
                "Lấy text"),
        };
    }

    public static string ResolvePackageDir(string outputPath)
    {
        var text = (outputPath ?? "").Trim().Trim('"');
        if (string.IsNullOrEmpty(text))
            return text;
        if (File.Exists(text) && string.Equals(Path.GetExtension(text), ".csv", StringComparison.OrdinalIgnoreCase))
            return Path.GetDirectoryName(text) ?? text;
        return text;
    }

    public static bool HasTranslations(string csvPath)
        => CountCsvTranslations(csvPath).Translated > 0;

    private static (int Total, int Translated) CountCsvTranslations(string csvPath)
    {
        try
        {
            using var reader = new StreamReader(csvPath, Encoding.UTF8, detectEncodingFromByteOrderMarks: true);
            using var records = CsvFieldReader.ReadRecords(reader).GetEnumerator();
            if (!records.MoveNext()) return default;

            var cols = records.Current;
            var transIdx = -1;
            for (var i = 0; i < cols.Length; i++)
            {
                var name = cols[i].Trim();
                if (name is "translation" or "translated_text")
                {
                    transIdx = i;
                    break;
                }
            }
            if (transIdx < 0) return default;

            var total = 0;
            var translated = 0;
            while (records.MoveNext())
            {
                var parts = records.Current;
                if (parts.Length == 1 && string.IsNullOrWhiteSpace(parts[0]))
                    continue;
                total++;
                if (parts.Length < cols.Length)
                    continue;
                if (!string.IsNullOrWhiteSpace(parts[transIdx]))
                    translated++;
            }
            return (total, translated);
        }
        catch
        {
            return default;
        }
    }

    private static int CountCsvDataRows(string csvPath)
    {
        if (!File.Exists(csvPath))
            return 0;
        try
        {
            var count = 0;
            using var reader = new StreamReader(csvPath, Encoding.UTF8, detectEncodingFromByteOrderMarks: true);
            using var records = CsvFieldReader.ReadRecords(reader).GetEnumerator();
            if (!records.MoveNext())
                return 0;
            while (records.MoveNext())
            {
                var parts = records.Current;
                if (parts.Length != 1 || !string.IsNullOrWhiteSpace(parts[0]))
                    count++;
            }
            return count;
        }
        catch
        {
            return 0;
        }
    }
}
