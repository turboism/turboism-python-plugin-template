<#
.SYNOPSIS
Set up .venv, install the verified turboism_sdk wheel, and configure plugin metadata via turboism-plugin init.
#>
[CmdletBinding()]
param(
    [string]$Channel = '',
    [string]$Version = '',
    [string]$Wheel = '',
    [string]$Repo = '',
    [string]$Python = 'python',
    [string]$Id = '',
    [string]$Name = '',
    [string]$Module = '',
    [string]$ClassName = '',
    [string]$Author = '',
    [string]$RequiresCubism = '',
    [string]$CubismVersions = '',
    [Alias('y')][switch]$Yes,
    [switch]$NonInteractive,
    [Alias('h')][switch]$Help,
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$RemainingArgs = @()
)

$ErrorActionPreference = 'Stop'

function Show-Usage {
    @"
Usage: .\scripts\setup.ps1 [options]

Options:
  -Channel, --channel <beta|stable>       Release channel to resolve (default: beta)
  -Version, --version <version>           Explicit Turboism release version (e.g. 0.70.19-beta.1)
  -Wheel, --wheel <local-whl>             Install from a local turboism_sdk wheel without network access
  -Python, --python <bin>                 Python 3.10+ interpreter to create .venv (default: python)
  -Id, --id <plugin-id>                   Reverse-domain plugin ID (e.g. com.example.my-plugin)
  -Name, --name <display-name>            Human-readable plugin name (e.g. "My Python Plugin")
  -Module, --module <entry-module>        Entry Python module path (e.g. main.py)
  -ClassName, --class-name <ClassName>    Entry plugin class name (e.g. StarterPlugin)
  -Author, --author <author-name>         Plugin author name (e.g. "Your Name")
  -RequiresCubism, --requires-cubism <b>  Set environment.requiresCubism in plugin.json (true or false)
  -CubismVersions, --cubism-versions <v>  Comma-separated supported Cubism Editor versions
  -Yes, -NonInteractive, -y, --yes        Run without interactive prompts, using flags or existing defaults
  -Help, -h, --help                       Show this help message
"@ | Write-Host
}

for ($i = 0; $i -lt $RemainingArgs.Count; $i++) {
    $arg = $RemainingArgs[$i]
    switch -Regex ($arg) {
        '^--channel$'              { $i++; if ($i -ge $RemainingArgs.Count) { throw '--channel requires a value' }; $Channel = $RemainingArgs[$i]; continue }
        '^--channel=(.+)$'         { $Channel = $Matches[1]; continue }
        '^--version$'              { $i++; if ($i -ge $RemainingArgs.Count) { throw '--version requires a value' }; $Version = $RemainingArgs[$i]; continue }
        '^--version=(.+)$'         { $Version = $Matches[1]; continue }
        '^--wheel$'                { $i++; if ($i -ge $RemainingArgs.Count) { throw '--wheel requires a value' }; $Wheel = $RemainingArgs[$i]; continue }
        '^--wheel=(.+)$'           { $Wheel = $Matches[1]; continue }
        '^--repo$'                 { $i++; if ($i -ge $RemainingArgs.Count) { throw '--repo requires a value' }; $Repo = $RemainingArgs[$i]; continue }
        '^--repo=(.+)$'            { $Repo = $Matches[1]; continue }
        '^--python$'               { $i++; if ($i -ge $RemainingArgs.Count) { throw '--python requires a value' }; $Python = $RemainingArgs[$i]; continue }
        '^--python=(.+)$'          { $Python = $Matches[1]; continue }
        '^--id$'                   { $i++; if ($i -ge $RemainingArgs.Count) { throw '--id requires a value' }; $Id = $RemainingArgs[$i]; continue }
        '^--id=(.+)$'              { $Id = $Matches[1]; continue }
        '^--name$'                 { $i++; if ($i -ge $RemainingArgs.Count) { throw '--name requires a value' }; $Name = $RemainingArgs[$i]; continue }
        '^--name=(.+)$'            { $Name = $Matches[1]; continue }
        '^--module$'               { $i++; if ($i -ge $RemainingArgs.Count) { throw '--module requires a value' }; $Module = $RemainingArgs[$i]; continue }
        '^--module=(.+)$'          { $Module = $Matches[1]; continue }
        '^--class-name$'           { $i++; if ($i -ge $RemainingArgs.Count) { throw '--class-name requires a value' }; $ClassName = $RemainingArgs[$i]; continue }
        '^--class-name=(.+)$'      { $ClassName = $Matches[1]; continue }
        '^--author$'               { $i++; if ($i -ge $RemainingArgs.Count) { throw '--author requires a value' }; $Author = $RemainingArgs[$i]; continue }
        '^--author=(.+)$'          { $Author = $Matches[1]; continue }
        '^--requires-cubism$'      { $i++; if ($i -ge $RemainingArgs.Count) { throw '--requires-cubism requires a value' }; $RequiresCubism = $RemainingArgs[$i]; continue }
        '^--requires-cubism=(.+)$' { $RequiresCubism = $Matches[1]; continue }
        '^--cubism-versions$'      { $i++; if ($i -ge $RemainingArgs.Count) { throw '--cubism-versions requires a value' }; $CubismVersions = $RemainingArgs[$i]; continue }
        '^--cubism-versions=(.+)$' { $CubismVersions = $Matches[1]; continue }
        '^(-y|--yes|--non-interactive)$' { $NonInteractive = $true; continue }
        '^(-h|--help)$'            { $Help = $true; continue }
        default                    { throw "Unknown option: $arg (run with -Help for usage)" }
    }
}

if ($Help) {
    Show-Usage
    exit 0
}

& $Python -c "import sys; assert sys.version_info >= (3, 10), f'Python 3.10+ required, found {sys.version}'"
if ($LASTEXITCODE -ne 0) {
    throw 'Python 3.10+ is required.'
}

$ImplScript = Join-Path $PSScriptRoot '_setup_impl.py'
$ForwardArgs = [System.Collections.Generic.List[string]]::new()

if (-not [string]::IsNullOrWhiteSpace($Channel))        { $ForwardArgs.Add('--channel'); $ForwardArgs.Add($Channel) }
if (-not [string]::IsNullOrWhiteSpace($Version))        { $ForwardArgs.Add('--version'); $ForwardArgs.Add($Version) }
if (-not [string]::IsNullOrWhiteSpace($Wheel))          { $ForwardArgs.Add('--wheel'); $ForwardArgs.Add($Wheel) }
if (-not [string]::IsNullOrWhiteSpace($Repo))           { $ForwardArgs.Add('--repo'); $ForwardArgs.Add($Repo) }
if (-not [string]::IsNullOrWhiteSpace($Id))             { $ForwardArgs.Add('--id'); $ForwardArgs.Add($Id) }
if (-not [string]::IsNullOrWhiteSpace($Name))           { $ForwardArgs.Add('--name'); $ForwardArgs.Add($Name) }
if (-not [string]::IsNullOrWhiteSpace($Module))         { $ForwardArgs.Add('--module'); $ForwardArgs.Add($Module) }
if (-not [string]::IsNullOrWhiteSpace($ClassName))      { $ForwardArgs.Add('--class-name'); $ForwardArgs.Add($ClassName) }
if (-not [string]::IsNullOrWhiteSpace($Author))         { $ForwardArgs.Add('--author'); $ForwardArgs.Add($Author) }
if (-not [string]::IsNullOrWhiteSpace($RequiresCubism)) { $ForwardArgs.Add('--requires-cubism'); $ForwardArgs.Add($RequiresCubism) }
if (-not [string]::IsNullOrWhiteSpace($CubismVersions)) { $ForwardArgs.Add('--cubism-versions'); $ForwardArgs.Add($CubismVersions) }
if ($Yes -or $NonInteractive -or $env:CI -eq 'true' -or -not [Environment]::UserInteractive) {
    $ForwardArgs.Add('--non-interactive')
}

& $Python $ImplScript @ForwardArgs
exit $LASTEXITCODE
