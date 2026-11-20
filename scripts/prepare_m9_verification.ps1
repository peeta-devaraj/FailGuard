param([string]$Output = '.setup/m9-verification')
$ErrorActionPreference = 'Stop'
$workspace = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$target = [System.IO.Path]::GetFullPath((Join-Path $workspace $Output))
if (-not $target.StartsWith(($workspace + [System.IO.Path]::DirectorySeparatorChar), [System.StringComparison]::OrdinalIgnoreCase)) { throw 'Verification workspace must remain inside the project' }
if (Test-Path -LiteralPath $target) { throw 'Use a new isolated verification workspace' }
New-Item -ItemType Directory -Path $target | Out-Null
foreach ($name in @('src','scripts','tests','configs')) {
    Copy-Item -LiteralPath (Join-Path $workspace $name) -Destination (Join-Path $target $name) -Recurse
}
Copy-Item -LiteralPath (Join-Path $workspace 'pyproject.toml') -Destination $target
New-Item -ItemType Junction -Path (Join-Path $target '.venv') -Target (Join-Path $workspace '.venv') | Out-Null
New-Item -ItemType Junction -Path (Join-Path $target 'data') -Target (Join-Path $workspace 'data') | Out-Null
New-Item -ItemType Directory -Path (Join-Path $target 'experiments') | Out-Null
foreach ($directory in Get-ChildItem -LiteralPath (Join-Path $workspace 'experiments') -Directory) {
    $destination = Join-Path (Join-Path $target 'experiments') $directory.Name
    if ($directory.Name -eq 'results') {
        Copy-Item -LiteralPath $directory.FullName -Destination $destination -Recurse
    } else {
        New-Item -ItemType Junction -Path $destination -Target $directory.FullName | Out-Null
    }
}
Write-Output "Prepared isolated established-suite workspace: $target"
