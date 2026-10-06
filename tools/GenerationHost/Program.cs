using System.Globalization;

namespace Modops.GenerationHost;

internal static class Program
{
    private static async Task<int> Main(string[] args)
    {
        // Set all numeric culture before request parsing or engine resolution.
        CultureInfo.CurrentCulture = CultureInfo.InvariantCulture;
        CultureInfo.CurrentUICulture = CultureInfo.InvariantCulture;
        CultureInfo.DefaultThreadCurrentCulture = CultureInfo.InvariantCulture;
        CultureInfo.DefaultThreadCurrentUICulture = CultureInfo.InvariantCulture;
        if (args.Length != 4 || args[0] != "--request" || args[2] != "--sha256"
            || args[3].Length != 64 || args[3].Any(c => !((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f')))) return 2;
        Evidence? evidence = null;
        var previousOut = Console.Out;
        var previousError = Console.Error;
        try
        {
            HostRequest request = Protocol.Read(args[1], args[3]);
            evidence = new Evidence(request);
            Console.SetOut(evidence.Diagnostics); Console.SetError(evidence.Diagnostics);
            evidence.Stage("request_validated");
            SessionFacts facts = await EngineSession.Run(request, evidence);
            Console.SetOut(previousOut); Console.SetError(previousError);
            try { evidence.Dispose(); }
            catch (Exception e) { facts.Finalized = false; facts.Exception ??= e.GetType().FullName; }
            // Terminal is last: false/exception/disposal/diagnostic failures
            // are retained evidence, never a completed sequence verdict.
            evidence.Publish(facts);
            return facts.Discovery && facts.Preload && facts.Returned && facts.Success == true
                && facts.Finalized && !evidence.Diagnostics.Failed && facts.Exception is null ? 0 : 5;
        }
        catch
        {
            // Never delete partial evidence, replace a terminal, or retry.
            return 5;
        }
        finally
        {
            Console.SetOut(previousOut); Console.SetError(previousError);
            try { evidence?.Dispose(); } catch { /* exit is already refusal */ }
        }
    }
}
