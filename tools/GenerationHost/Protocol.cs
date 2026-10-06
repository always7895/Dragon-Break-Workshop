using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace Modops.GenerationHost;

internal sealed record CatalogueItem(string Group, string Folder, string Metadata, long Bytes, string Sha256,
    string Code, string Name, string Format, bool Active, uint Priority);
internal sealed record HostRequest(string Sha256, string Nonce, string Gid, string Admission, string CatalogueSha256,
    OwnedPaths Paths, IReadOnlyList<CatalogueItem> Catalogue, Dictionary<string, bool> ProviderRoots, Dictionary<string, string> Producer);

internal static class Protocol
{
    internal const int RequestMax = 8 << 20;
    internal const int MessageMax = 65536;
    internal static string Hash(byte[] raw) => Convert.ToHexString(SHA256.HashData(raw)).ToLowerInvariant();
    internal static void Keys(JsonElement element, params string[] keys)
    {
        if (element.ValueKind != JsonValueKind.Object || !element.EnumerateObject().Select(p => p.Name).Order().SequenceEqual(keys.Order()))
            throw new InvalidDataException("Protocol keys differ");
    }
    internal static JsonDocument Json(byte[] raw)
    {
        // Strict UTF-8, depth, duplicate-key and number framing, including nested objects.
        _ = new UTF8Encoding(false, true).GetString(raw);
        var document = JsonDocument.Parse(raw, new JsonDocumentOptions { MaxDepth = 20 });
        try { Unique(document.RootElement); return document; }
        catch { document.Dispose(); throw; }
    }
    private static void Unique(JsonElement value)
    {
        if (value.ValueKind == JsonValueKind.Object)
        {
            var seen = new HashSet<string>(StringComparer.Ordinal);
            foreach (var property in value.EnumerateObject())
            {
                if (!seen.Add(property.Name)) throw new InvalidDataException("Duplicate key");
                Unique(property.Value);
            }
        }
        else if (value.ValueKind == JsonValueKind.Array)
            foreach (var item in value.EnumerateArray()) Unique(item);
    }
    internal static string Text(JsonElement value, string key, int max = 4096)
    {
        var field = value.GetProperty(key);
        if (field.ValueKind != JsonValueKind.String) throw new InvalidDataException("String field required");
        string result = field.GetString()!;
        if (result.Length == 0 || Encoding.UTF8.GetByteCount(result) > max || result.Any(c => c < 32))
            throw new InvalidDataException("Bounded text required");
        return result;
    }
    private static string Hex(JsonElement value, string key, int count = 64)
    {
        string result = Text(value, key, count);
        if (result.Length != count || result.Any(c => !((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))))
            throw new InvalidDataException("Invalid digest/nonce");
        return result;
    }
    internal static HostRequest Read(string path, string sha)
    {
        OwnedPaths.Plain(path, false, true);
        using var file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
        if (file.Length < 2 || file.Length > RequestMax) throw new InvalidDataException("Request size refused");
        byte[] raw = new byte[(int)file.Length];
        file.ReadExactly(raw);
        if (Hash(raw) != sha) throw new InvalidDataException("Request digest differs");
        using var document = Json(raw);
        var d = document.RootElement;
        Keys(d, "schema", "nonce", "gid", "admission_sha256", "catalogue_sha256", "catalogue_json", "provider_roots", "run_root", "outcome_root", "producer");
        if (Text(d, "schema") != "modops.engine-host-request.v1") throw new InvalidDataException("Request schema differs");
        string catalogueText = d.GetProperty("catalogue_json").GetString() ?? throw new InvalidDataException("Catalogue absent");
        byte[] catalogueRaw = new UTF8Encoding(false, true).GetBytes(catalogueText);
        string catalogueSha = Hex(d, "catalogue_sha256");
        if (catalogueRaw.Length > RequestMax / 2 || Hash(catalogueRaw) != catalogueSha) throw new InvalidDataException("Catalogue digest differs");
        using var catalogue = Json(catalogueRaw);
        if (catalogue.RootElement.ValueKind != JsonValueKind.Array || catalogue.RootElement.GetArrayLength() > 4104)
            throw new InvalidDataException("Catalogue bound refused");
        var paths = new OwnedPaths(Text(d, "run_root"), Text(d, "outcome_root"), path);
        var items = new List<CatalogueItem>();
        var codes = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var folders = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var row in catalogue.RootElement.EnumerateArray())
        {
            Keys(row, "group", "folder", "metadata", "bytes", "sha256", "code", "name", "format", "active", "priority");
            string group = Text(row, "group"), format = Text(row, "format"), folder = Text(row, "folder"), metadata = Text(row, "metadata");
            string code = Text(row, "code", 64), name = Text(row, "name", 512);
            if (code.Any(c => c < 32 || c > 126) || !codes.Add(code) || !folders.Add(folder)) throw new InvalidDataException("Ambiguous catalogue identity");
            string expectedBase = group switch
            {
                "asset-nemesis" => "app/Nemesis_Engine/mod", "asset-pandora" => "app/Pandora_Engine/mod",
                "data-nemesis" => "game/Data/Nemesis_Engine/mod", "data-pandora" => "game/Data/Pandora_Engine/mod",
                _ => throw new InvalidDataException("Unknown catalogue group")
            };
            string expectedFormat = group.EndsWith("nemesis", StringComparison.Ordinal) ? "Nemesis" : "Pandora";
            if (format != expectedFormat || !folder.StartsWith(expectedBase + "/", StringComparison.Ordinal)
                || folder[(expectedBase.Length + 1)..].Contains('/')
                || metadata != folder + (format == "Nemesis" ? "/info.ini" : "/info.xml"))
                throw new InvalidDataException("Catalogue root/format differs");
            long bytes = row.GetProperty("bytes").GetInt64();
            if (bytes <= 0 || bytes > 65536) throw new InvalidDataException("Metadata bound refused");
            items.Add(new(group, folder, metadata, bytes, Hex(row, "sha256"), code, name, format,
                row.GetProperty("active").GetBoolean(), row.GetProperty("priority").GetUInt32()));
        }
        if (items.Count == 0 || items.Select((x, i) => x.Priority == (uint)i).Any(ok => !ok) || items.Any(x => !x.Active))
            throw new InvalidDataException("Fixed selection policy differs");
        var roots = d.GetProperty("provider_roots");
        Keys(roots, "asset-nemesis", "asset-pandora", "data-nemesis", "data-pandora");
        var providerRoots = roots.EnumerateObject().ToDictionary(p => p.Name, p => p.Value.GetBoolean());
        var producer = d.GetProperty("producer");
        Keys(producer, "host", "engine", "api");
        return new(sha, Hex(d, "nonce", 32), Hex(d, "gid", 12), Hex(d, "admission_sha256"), catalogueSha, paths, items, providerRoots,
            new() { ["host"] = Text(producer, "host"), ["engine"] = Text(producer, "engine"), ["api"] = Text(producer, "api") });
    }

    internal static Dictionary<string, string> Producers() => new()
    {
        ["host"] = typeof(Program).Assembly.GetName().FullName!,
        ["engine"] = typeof(Pandora.Models.Engine.EngineRunner).Assembly.GetName().FullName,
        ["api"] = typeof(Pandora.API.Patch.IModInfo).Assembly.GetName().FullName
    };
}

internal sealed class Evidence : IDisposable
{
    private readonly HostRequest request;
    private readonly FileStream stages;
    internal readonly BoundedDiagnostics Diagnostics;
    private bool closed;
    internal Evidence(HostRequest request)
    {
        this.request = request;
        stages = new FileStream(Path.Combine(request.Paths.Outcome, "stages.jsonl"), FileMode.CreateNew, FileAccess.Write, FileShare.Read);
        Diagnostics = new BoundedDiagnostics(Path.Combine(request.Paths.Outcome, "diagnostics.bin"));
    }
    internal void Stage(string name)
    {
        byte[] raw = JsonSerializer.SerializeToUtf8Bytes(new Dictionary<string, string> { ["stage"] = name });
        stages.Write(raw); stages.WriteByte(10); stages.Flush(true);
    }
    internal void Publish(SessionFacts facts)
    {
        if (!closed) throw new InvalidOperationException("Evidence must be finalized before terminal publication");
        var doc = new Dictionary<string, object?>
        {
            ["schema"] = "modops.engine-host-outcome.v1", ["terminal"] = true,
            ["request_sha256"] = request.Sha256, ["nonce"] = request.Nonce, ["gid"] = request.Gid,
            ["admission_sha256"] = request.Admission, ["catalogue_sha256"] = request.CatalogueSha256,
            ["producer"] = Protocol.Producers(), ["culture"] = "invariant",
            ["discovery_complete"] = facts.Discovery, ["preload_complete"] = facts.Preload, ["run_returned"] = facts.Returned,
            ["engine_success"] = facts.Success, ["duration_ticks"] = facts.Duration, ["message"] = facts.Message,
            ["selected"] = facts.Selected, ["finalization_complete"] = facts.Finalized,
            // This is the owned console sink and bounded returned Message,
            // not an assertion about desktop/global logger completion.
            ["diagnostics_complete"] = facts.Returned && facts.Finalized && facts.Exception is null && !Diagnostics.Failed,
            ["exception_type"] = facts.Exception,
            ["generation_ready"] = false, ["runtime_ready"] = false, ["accepted"] = false
        };
        byte[] raw = JsonSerializer.SerializeToUtf8Bytes(doc);
        if (raw.Length > Protocol.RequestMax) throw new InvalidDataException("Outcome bound refused");
        string partial = Path.Combine(request.Paths.Outcome, "outcome.partial");
        using (var file = new FileStream(partial, FileMode.CreateNew, FileAccess.Write, FileShare.Read))
        { file.Write(raw); file.Flush(true); }
        System.IO.File.Move(partial, Path.Combine(request.Paths.Outcome, "outcome.json"), false);
    }
    public void Dispose()
    {
        if (closed) return;
        // Attempt both finalizations even when one fails. No failure is success.
        Exception? error = null;
        try { Diagnostics.Dispose(); } catch (Exception e) { error = e; }
        try { stages.Flush(true); stages.Dispose(); } catch (Exception e) { error ??= e; }
        closed = true;
        if (error is not null) throw error;
    }
}

internal sealed class BoundedDiagnostics : TextWriter
{
    private readonly FileStream stream;
    private readonly object gate = new();
    private int size;
    internal bool Failed { get; private set; }
    public override Encoding Encoding => new UTF8Encoding(false, true);
    internal BoundedDiagnostics(string path) => stream = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.Read);
    public override void Write(char value) => Write(value.ToString());
    public override void Write(string? value)
    {
        if (value is null) return;
        lock (gate)
        {
            try
            {
                byte[] raw = Encoding.GetBytes(value);
                if (raw.Length > (1 << 20) - size) throw new InvalidDataException("Diagnostic limit exceeded");
                stream.Write(raw); size += raw.Length;
            }
            catch { Failed = true; throw; }
        }
    }
    public override void Flush() { lock (gate) { try { stream.Flush(true); } catch { Failed = true; throw; } } }
    protected override void Dispose(bool disposing)
    {
        if (disposing) lock (gate)
        {
            try { stream.Flush(true); } catch { Failed = true; throw; }
            finally { stream.Dispose(); }
        }
        base.Dispose(disposing);
    }
}
