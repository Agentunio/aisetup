$ErrorActionPreference = "Stop"

$entrypoint = Join-Path $PSScriptRoot "ai_setup.py"
$pythonCommand = $null
$pythonPrefix = @()

if ($env:OS -eq "Windows_NT") {
    $launcher = Get-Command "py" -CommandType Application -ErrorAction SilentlyContinue
    if ($null -ne $launcher) {
        $pythonCommand = $launcher.Source
        $pythonPrefix = @("-3")
    }
}

if ($null -eq $pythonCommand) {
    foreach ($candidate in @("python3", "python")) {
        $launcher = Get-Command $candidate -CommandType Application -ErrorAction SilentlyContinue
        if ($null -ne $launcher) {
            $pythonCommand = $launcher.Source
            break
        }
    }
}

if ($null -eq $pythonCommand) {
    Write-Error "Python 3.11 or newer is required."
    exit 1
}

& $pythonCommand @pythonPrefix $entrypoint "restore" @args
exit $LASTEXITCODE
