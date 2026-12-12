# Windows recipe, not a chezmoi target (Windows is not managed by this repo yet).
# Install as the AllUsersAllHosts profile of PowerShell 7: "$PSHOME\profile.ps1".
# Which machines get it, and the SSH DefaultShell/system PATH policy, are machine policy kept privately.
#
# AllUsersAllHosts profile. OpenSSH sessions start with only the machine PATH;
# rebuild it from the expanded Machine + User PATH (deduplicated, Machine first),
# keeping any other entries the process already had at the end. SSH sessions only.
if ($env:SSH_CONNECTION) {
    & {
        $seen = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
        $out = [System.Collections.Generic.List[string]]::new()
        $sources = [Environment]::GetEnvironmentVariable('Path', 'Machine'),
                   [Environment]::GetEnvironmentVariable('Path', 'User'),
                   $env:Path
        foreach ($src in $sources) {
            foreach ($dir in ("$src" -split ';')) {
                $dir = $dir.Trim()
                if ($dir -and $seen.Add($dir.TrimEnd('\'))) { $out.Add($dir) }
            }
        }
        $env:Path = $out -join ';'
    }
}

