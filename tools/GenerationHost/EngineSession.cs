using Microsoft.Extensions.DependencyInjection;
using Pandora.API.Patch;
using Pandora.API.Patch.IOManagers;
using Pandora.API.Patch.Skyrim64;
using Pandora.API.Patch.Skyrim64.AnimData;
using Pandora.API.Patch.Skyrim64.AnimSetData;
using Pandora.Paths.Abstractions;
using Pandora.Models.Engine;
using Pandora.Models.Patch.Configs;
using Pandora.Models.Patch.IO.Skyrim64;
using Pandora.Models.Patch.Skyrim64;
using Pandora.Models.Patch.Skyrim64.AnimData;
using Pandora.Models.Patch.Skyrim64.AnimSetData;
using Pandora.Models.Patch.Skyrim64.Format.Pandora;
using Pandora.Models.Patch.Skyrim64.Format.Nemesis;
using Pandora.Mods.Providers;
using System.Security.Cryptography;
using System.Text;

namespace Modops.GenerationHost;

internal sealed class SessionFacts
{
    internal bool Discovery, Preload, Returned, Finalized;
    internal bool? Success;
    internal long? Duration;
    internal string? Message, Exception;
    internal List<Dictionary<string, object?>> Selected = new();
}

internal static class EngineSession
{
    private static ServiceProvider Graph(OwnedPaths paths)
    {
        var services = new ServiceCollection();
        services.AddSingleton<IEnginePathsFacade>(paths);
        services.AddScoped<IMetaDataExporter<IPackFile>>(s => new PackFileExporter(s.GetRequiredService<IEnginePathsFacade>()));
        services.AddScoped<IProjectManager>(s => new ProjectManager(s.GetRequiredService<IEnginePathsFacade>()));
        services.AddScoped<IAnimDataManager>(s => new AnimDataManager(s.GetRequiredService<IEnginePathsFacade>()));
        services.AddScoped<IAnimSetDataManager>(s => new AnimSetDataManager(s.GetRequiredService<IEnginePathsFacade>()));
        services.AddScoped<PandoraAssembler>(s => new PandoraAssembler(s.GetRequiredService<IEnginePathsFacade>(),
            s.GetRequiredService<IMetaDataExporter<IPackFile>>(), s.GetRequiredService<IProjectManager>(),
            s.GetRequiredService<IAnimDataManager>(), s.GetRequiredService<IAnimSetDataManager>()));
        services.AddScoped<PandoraBridgedAssembler>(s => new PandoraBridgedAssembler(s.GetRequiredService<PandoraAssembler>()));
        services.AddScoped<NemesisAssembler>(s => new NemesisAssembler(s.GetRequiredService<IEnginePathsFacade>(),
            s.GetRequiredService<IMetaDataExporter<IPackFile>>(), s.GetRequiredService<IProjectManager>(),
            s.GetRequiredService<IAnimDataManager>(), s.GetRequiredService<IAnimSetDataManager>(), s.GetRequiredService<PandoraBridgedAssembler>()));
        // ProjectManager owns its FNISParser. No second parser, app services,
        // ApplicationPaths, settings, discovery plugins or viewmodels.
        return services.BuildServiceProvider(new ServiceProviderOptions { ValidateScopes = true, ValidateOnBuild = true });
    }

    private static void Metadata(HostRequest request)
    {
        // Prove all four immediate-directory memberships before any provider call.
        foreach (var (group, relative) in Groups())
        {
            string root = request.Paths.Member(relative);
            var expected = request.Catalogue.Where(x => x.Group == group).ToList();
            bool present = request.ProviderRoots[group];
            OwnedPaths.Plain(root, true, present);
            if (Directory.Exists(root) != present || (!present && expected.Count != 0))
                throw new InvalidDataException("Provider root presence differs from inventory");
            if (!present) continue;
            var actual = Directory.EnumerateFileSystemEntries(root).ToList();
            if (actual.Count != expected.Count || actual.Any(p => !Directory.Exists(p))
                || actual.Select(p => Path.GetFileName(p)).Distinct(StringComparer.OrdinalIgnoreCase).Count() != actual.Count)
                throw new InvalidDataException("Mod-directory membership differs");
            foreach (string path in actual)
            {
                OwnedPaths.Plain(path, true, true);
                if (!expected.Any(x => String.Equals(request.Paths.Member(x.Folder), path, StringComparison.OrdinalIgnoreCase)))
                    throw new InvalidDataException("Unexpected mod folder");
            }
        }
        foreach (var row in request.Catalogue)
        {
            string path = OwnedPaths.Plain(request.Paths.Member(row.Metadata), false, true);
            using var input = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
            if (input.Length != row.Bytes || Convert.ToHexString(SHA256.HashData(input)).ToLowerInvariant() != row.Sha256)
                throw new InvalidDataException("Metadata bytes differ");
        }
    }
    private static (string, string)[] Groups() =>
    [
        ("asset-nemesis", "app/Nemesis_Engine/mod"), ("asset-pandora", "app/Pandora_Engine/mod"),
        ("data-nemesis", "game/Data/Nemesis_Engine/mod"), ("data-pandora", "game/Data/Pandora_Engine/mod")
    ];
    private static string Diagnostic(string? text)
    {
        if (text is null || Encoding.UTF8.GetByteCount(text) > 4096) throw new InvalidDataException("Unbounded provider diagnostic");
        return text;
    }
    private static async Task<List<IModInfo>> Discover(HostRequest request, SessionFacts facts)
    {
        Metadata(request);
        var nemesis = new NemesisModInfoProvider();
        var pandora = new PandoraModInfoProvider();
        // Preserve provider lists and their origins; no HashSet union or catch-and-empty loader.
        var groups = new List<(string Group, List<IModInfo> Mods)>();
        foreach (var (group, relative) in Groups())
        {
            string path = request.Paths.Member(relative);
            var list = group.EndsWith("nemesis", StringComparison.Ordinal)
                ? await nemesis.GetInstalledMods(path) : await pandora.GetInstalledMods(path);
            groups.Add((group, list ?? throw new InvalidDataException("Null provider list")));
        }
        var matched = new Dictionary<uint, IModInfo>();
        var codes = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var folders = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var (group, mods) in groups)
        {
            var expected = request.Catalogue.Where(x => x.Group == group).ToList();
            if (mods.Count != expected.Count) throw new InvalidDataException("Provider skipped catalogue metadata");
            foreach (IModInfo mod in mods)
            {
                if (mod is null || mod.Code is null || mod.Folder is null || !codes.Add(mod.Code)
                    || !folders.Add(mod.Folder.FullName)) throw new InvalidDataException("Null/duplicate discovered identity");
                var row = expected.SingleOrDefault(x => String.Equals(request.Paths.Member(x.Folder), mod.Folder.FullName, StringComparison.OrdinalIgnoreCase));
                if (row is null || mod.Code != row.Code || mod.Name != row.Name
                    || (row.Format == "Nemesis" ? mod.Format != IModInfo.ModFormat.Nemesis : mod.Format != IModInfo.ModFormat.Pandora))
                    throw new InvalidDataException("Discovered identity differs from catalogue");
                OwnedPaths.Plain(mod.Folder.FullName, true, true);
                matched.Add(row.Priority, mod);
            }
        }
        Metadata(request); // no provider may change the bound input metadata
        var selected = new List<IModInfo>();
        foreach (var row in request.Catalogue)
        {
            IModInfo mod = matched[row.Priority];
            mod.Active = row.Active; mod.Priority = row.Priority;
            if (mod.Active != row.Active || mod.Priority != row.Priority) throw new InvalidDataException("Selection readback differs");
            selected.Add(mod);
            facts.Selected.Add(new()
            {
                ["group"] = row.Group, ["folder"] = row.Folder, ["code"] = mod.Code, ["name"] = mod.Name,
                ["format"] = row.Format, ["active"] = mod.Active, ["priority"] = mod.Priority,
                ["author"] = Diagnostic(mod.Author), ["url"] = Diagnostic(mod.URL), ["version"] = Diagnostic(mod.Version?.ToString())
            });
        }
        return selected;
    }
    internal static async Task<SessionFacts> Run(HostRequest request, Evidence evidence)
    {
        var facts = new SessionFacts();
        ServiceProvider? root = null;
        PatcherFactory? factory = null;
        try
        {
            var producer = Protocol.Producers();
            if (producer.Any(p => request.Producer[p.Key] != p.Value)) throw new InvalidDataException("Producer identity differs");
            IReadOnlyList<IModInfo> selected = await Discover(request, facts);
            facts.Discovery = true; evidence.Stage("discovery_complete");
            root = Graph(request.Paths);
            factory = new PatcherFactory(root.GetRequiredService<IServiceScopeFactory>(), new SkyrimConfiguration());
            var runner = new EngineRunner(factory);
            await runner.PreloadAsync();
            facts.Preload = true; evidence.Stage("preload_complete");
            EngineResult result = await runner.RunAsync(selected); // exactly one real awaited typed call
            facts.Returned = true;
            facts.Success = result.IsSuccess;
            facts.Duration = result.Duration.Ticks;
            facts.Message = result.Message;
            if (facts.Message is not null && Encoding.UTF8.GetByteCount(facts.Message) > Protocol.MessageMax)
                throw new InvalidDataException("Engine message exceeds bound");
            evidence.Stage("run_returned");
        }
        catch (Exception e) { facts.Exception = e.GetType().FullName; }
        finally
        {
            bool disposed = true;
            // Factory owns its created patch scope; root owns container-managed
            // dependencies. Never manually double-dispose a dependency graph.
            try { factory?.Dispose(); } catch (Exception e) { disposed = false; facts.Exception ??= e.GetType().FullName; }
            try { if (root is not null) await root.DisposeAsync(); }
            catch (Exception e) { disposed = false; facts.Exception ??= e.GetType().FullName; }
            facts.Finalized = disposed;
            if (disposed) try { evidence.Stage("finalization_complete"); }
                catch (Exception e) { facts.Finalized = false; facts.Exception ??= e.GetType().FullName; }
        }
        return facts;
    }
}
