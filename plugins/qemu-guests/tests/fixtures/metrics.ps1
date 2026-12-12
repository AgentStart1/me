param($Collector, $Bin)
$ErrorActionPreference = 'Stop'
$state = Join-Path (Split-Path $Bin) "user's state"
$stop = Join-Path $state 'stop'

function Get-CimInstance {
    [pscustomobject]@{
        Name = 'qemu-system-x86_64.exe'
        CommandLine = '-name fixture'
        ProcessId = $PID
        NumberOfLogicalProcessors = 2
        TotalVisibleMemorySize = 4096
        FreePhysicalMemory = 1024
        PercentProcessorTime = 10
    }
}
function Start-Sleep { Set-Content -LiteralPath $stop -Value '0 1' }

# Exercise Windows PowerShell's native argument passing without connecting.
Add-Type -OutputAssembly (Join-Path $Bin 'ssh.exe') -OutputType ConsoleApplication -TypeDefinition @'
using System;
using System.IO;
class FakeSsh {
    static int Main(string[] args) {
        string path = Path.Combine(Path.GetDirectoryName(args[Array.IndexOf(args, "-i") + 1]),
                                   "metrics", "known_hosts");
        string option = "UserKnownHostsFile='" + path.Replace("\\", "/").Replace("'", "'\\''") + "'";
        int index = Array.IndexOf(args, option);
        if (index < 1 || args[index - 1] != "-o") return 1;
        File.WriteAllText(path, "fixture");
        Console.WriteLine("cpu 1 2 3 4 5 6 7 8");
        Console.WriteLine("MemTotal: 4096 kB");
        Console.WriteLine("MemAvailable: 1024 kB");
        return 0;
    }
}
'@
$env:PATH = "$Bin;$env:PATH"
& $Collector -VmName fixture -SshPort 2299 -SshKeyPath (Join-Path $state 'key') `
    -StopFile $stop -ReportPath (Join-Path $state 'metrics/latest.json')
