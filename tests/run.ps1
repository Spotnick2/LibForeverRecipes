# The library's checks, on the owner's machine: syntax, the Lua tests, the
# generator's tests, and that the data matches the newest shared references.
#   pwsh tests\run.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$lua = 'C:\Program Files (x86)\Lua\5.1\lua.exe'
$luac = 'C:\Program Files (x86)\Lua\5.1\luac.exe'
Push-Location $root
try {
    $files = Get-ChildItem -Recurse -Filter *.lua | Where-Object { $_.FullName -notmatch '\\\.git\\' }
    foreach ($f in $files) { & $luac -p $f.FullName; if ($LASTEXITCODE) { throw "luac: $($f.Name)" } }
    "syntax: $($files.Count) files"
    & $lua tests\test_lib.lua; if ($LASTEXITCODE) { throw 'Lua tests failed' }
    python -m unittest discover -s Tools\tests; if ($LASTEXITCODE) { throw 'generator tests failed' }
    python Tools\gen.py --check; if ($LASTEXITCODE) { throw 'the data is not the newest references: run python Tools\gen.py' }
} finally { Pop-Location }
