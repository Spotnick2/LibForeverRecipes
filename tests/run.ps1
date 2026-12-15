# The library's checks, on the owner's machine: syntax, the Lua tests, the
# generator's tests, and that the newest shared references change no record.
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
    # Exit 1: a record would change, so regenerate. Exit 2: an input stops it (a stale or
    # missing hotfix check included); gen.py's message says what to run, and regenerating
    # would stop the same way.
    python Tools\gen.py --check
    if ($LASTEXITCODE -eq 1) { throw 'the newest references change the data: run python Tools\gen.py' }
    if ($LASTEXITCODE) { throw "gen.py --check stopped on its inputs (exit $LASTEXITCODE): see its message above" }
} finally { Pop-Location }
