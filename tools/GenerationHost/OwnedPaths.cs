using Pandora.Paths.Abstractions;

namespace Modops.GenerationHost;

// Deliberately not ApplicationPaths/UserPaths: no migration, publication,
// executable-relative fallback or mutable defaults.
internal sealed class OwnedPaths : IEnginePathsFacade
{
    // DirectoryInfo/FileInfo themselves are mutable. Never publish the cached
    // object that determines another consumer's path: only immutable strings.
    private readonly string assembly, engine, template, data, output, outputEngine, meshes, previous, active, config;
    public DirectoryInfo AssemblyFolder => new(assembly);
    public DirectoryInfo EngineFolder => new(engine);
    public DirectoryInfo TemplateFolder => new(template);
    public DirectoryInfo GameDataFolder => new(data);
    public DirectoryInfo OutputFolder => new(output);
    public DirectoryInfo OutputEngineFolder => new(outputEngine);
    public DirectoryInfo OutputMeshesFolder => new(meshes);
    public FileInfo OutputPreviousFile => new(previous);
    public FileInfo ActiveModsFile => new(active);
    public FileInfo ConfigFile => new(config);
    public string Run { get; }
    public string Outcome { get; }

    public OwnedPaths(string run, string outcome, string request)
    {
        Run = Plain(run, true, true);
        string attempt = Directory.GetParent(Run)!.FullName;
        if (!String.Equals(Path.GetFileName(Run), "run", StringComparison.Ordinal))
            throw new InvalidDataException("Invalid owned run name");
        Outcome = Plain(outcome, true, true);
        if (!String.Equals(Outcome, Path.Combine(attempt, "engine-outcome"), StringComparison.OrdinalIgnoreCase)
            || !String.Equals(Path.GetDirectoryName(Plain(request, false, true)), attempt, StringComparison.OrdinalIgnoreCase)
            || !String.Equals(Path.GetFileName(request), "engine-request.json", StringComparison.Ordinal))
            throw new InvalidDataException("Request/outcome ownership relationship differs");
        assembly = Dir("app", true).FullName;
        engine = Dir("app/Pandora_Engine", true).FullName;
        template = Dir("app/Pandora_Engine/Skyrim/Template", true).FullName;
        data = Dir("game/Data", true).FullName;
        output = Dir("output", true).FullName;
        outputEngine = Dir("output/Pandora_Engine", true).FullName;
        meshes = Dir("output/meshes", false).FullName;
        previous = File("output/Pandora_Engine/PreviousOutput.txt", false).FullName;
        active = File("output/Pandora_Engine/ActiveMods.json", true).FullName;
        config = File("app/Settings.json", true).FullName;
        Plain(Path.Combine(Run, "host"), true, true);
        if (Directory.EnumerateFileSystemEntries(Outcome).Any())
            throw new InvalidDataException("Outcome directory is not fresh");
    }

    private DirectoryInfo Dir(string relative, bool exists) => new(Plain(Member(relative), true, exists));
    private FileInfo File(string relative, bool exists) => new(Plain(Member(relative), false, exists));
    public string Member(string relative)
    {
        if (String.IsNullOrEmpty(relative) || relative.Contains('\\') || relative.Contains(':')
            || relative.Split('/').Any(p => p.Length == 0 || p == "." || p == ".."))
            throw new InvalidDataException("Invalid owned member");
        string result = Path.GetFullPath(Path.Combine(Run, relative.Replace('/', Path.DirectorySeparatorChar)));
        if (!result.StartsWith(Run + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("Owned member escaped");
        return result;
    }

    internal static string Plain(string path, bool directory, bool required)
    {
        if (path.Length > 259 || path.Length < 4 || !Char.IsAsciiLetter(path[0]) || path[1] != ':' || path[2] != '\\'
            || path.Contains('/') || path[2..].Contains(':') || path.Any(c => c < 32)
            || path[3..].Split('\\').Any(p => p.Length == 0 || p == "." || p == ".." || p.EndsWith(' ') || p.EndsWith('.')
                || p.IndexOfAny(['<', '>', '"', '|', '?', '*']) >= 0 || System.Text.RegularExpressions.Regex.IsMatch(p, @"~\d"))
            || !String.Equals(Path.GetFullPath(path), path, StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("Noncanonical owned path");
        bool present = System.IO.File.Exists(path) || Directory.Exists(path);
        if (required && !present) throw new InvalidDataException("Required owned path absent");
        if (present && Directory.Exists(path) != directory) throw new InvalidDataException("Owned path kind differs");
        string? cursor = present ? path : Path.GetDirectoryName(path);
        // Optional absent provider roots may have more than one absent parent;
        // climb to existing ancestry without inventing directories.
        while (cursor is not null && !System.IO.File.Exists(cursor) && !Directory.Exists(cursor))
            cursor = Path.GetDirectoryName(cursor);
        while (cursor is not null)
        {
            if ((System.IO.File.GetAttributes(cursor) & FileAttributes.ReparsePoint) != 0)
                throw new InvalidDataException("Reparse ancestry refused");
            cursor = Path.GetDirectoryName(cursor);
        }
        return path;
    }
}
