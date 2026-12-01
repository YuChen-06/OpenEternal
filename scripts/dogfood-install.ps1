param(
    [string]$WorkDir = ".tmp_dogfood",
    [int]$Port = 8765,
    [switch]$SkipFrontendInstall
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$runRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("openeternal-dogfood-" + [guid]::NewGuid().ToString("N"))
$shadowRoot = Join-Path $runRoot "shadow"
$artifactRoot = Join-Path $runRoot "artifacts"
$workPath = Join-Path $artifactRoot "dogfood"
$distDir = Join-Path $artifactRoot "dist"
New-Item -ItemType Directory -Force $workPath | Out-Null

$venv = Join-Path $workPath "venv"
$homeDir = Join-Path $shadowRoot "home"
$dataDir = Join-Path $shadowRoot "data"
$tempDir = Join-Path $shadowRoot "temp"
$qdrantDir = Join-Path $dataDir "vector"
$cursorPath = Join-Path $dataDir "state\local_media_cursor.json"
New-Item -ItemType Directory -Force $homeDir, $dataDir, $tempDir, $artifactRoot | Out-Null

$managedEnvNames = @(
    "HOME", "USERPROFILE", "TEMP", "TMP", "OPENETERNAL_DATA_DIR",
    "OPENETERNAL_DB_PATH", "OPENETERNAL_QDRANT_PATH",
    "OPENETERNAL_LOCAL_MEDIA_CURSOR_PATH", "OPENETERNAL_VERIFICATION_MODE",
    "OPENETERNAL_SHADOW_ROOT", "OPENETERNAL_ARTIFACT_ROOT", "UV_CACHE_DIR"
)
$originalEnv = @{}
foreach ($name in $managedEnvNames) {
    $originalEnv[$name] = [Environment]::GetEnvironmentVariable($name)
}
$env:UV_CACHE_DIR = Join-Path $artifactRoot "uv-cache"
$env:TEMP = $tempDir
$env:TMP = $tempDir
$env:HOME = $homeDir
$env:USERPROFILE = $homeDir
$env:OPENETERNAL_DATA_DIR = $dataDir
$env:OPENETERNAL_DB_PATH = Join-Path $dataDir "db\openeternal.db"
$env:OPENETERNAL_QDRANT_PATH = $qdrantDir
$env:OPENETERNAL_LOCAL_MEDIA_CURSOR_PATH = $cursorPath
$env:OPENETERNAL_VERIFICATION_MODE = "shadow"
$env:OPENETERNAL_SHADOW_ROOT = $shadowRoot
$env:OPENETERNAL_ARTIFACT_ROOT = $artifactRoot

$originalLocation = Get-Location
$server = $null
try {
    Set-Location $root
    if (-not $SkipFrontendInstall) {
        npm --prefix web ci
        if ($LASTEXITCODE -ne 0) { throw "frontend npm ci failed" }
    }
    npm --prefix web run build
    if ($LASTEXITCODE -ne 0) { throw "frontend build failed" }

    uv build --out-dir $distDir
    if ($LASTEXITCODE -ne 0) { throw "Python package build failed" }
    $wheel = Get-ChildItem (Join-Path $distDir "openeternal-*.whl") |
        Sort-Object LastWriteTime -Descending |
        Select-Object -First 1
    if ($null -eq $wheel) { throw "OpenEternal wheel not found" }

    python -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw "clean venv creation failed" }
    $python = Join-Path $venv "Scripts\python.exe"
    $cli = Join-Path $venv "Scripts\openeternal.exe"
    $wheelSpec = $wheel.FullName + "[web,mcp]"
    & $python -m pip install --disable-pip-version-check $wheelSpec
    if ($LASTEXITCODE -ne 0) { throw "wheel install failed" }

    & $python (Join-Path $root "scripts\check_wheel_contents.py") $wheel.FullName
    if ($LASTEXITCODE -ne 0) { throw "wheel content contract failed" }

    $init = (& $cli init --demo --json | Out-String | ConvertFrom-Json)
    if ($LASTEXITCODE -ne 0) { throw "demo initialization failed" }
    $claims = @(
        & $cli claim list --json |
            Where-Object { $_.Trim() } |
            ForEach-Object { $_ | ConvertFrom-Json }
    )
    if ($LASTEXITCODE -ne 0) { throw "claim list failed" }
    $recall = (& $cli recall person --name Alice | Out-String | ConvertFrom-Json)
    if ($LASTEXITCODE -ne 0) { throw "demo recall failed" }

    & $python (Join-Path $root "scripts\smoke_mcp_stdio.py")
    if ($LASTEXITCODE -ne 0) { throw "MCP STDIO smoke failed" }

    $server = Start-Process -FilePath $cli -ArgumentList @(
        "serve", "--host", "127.0.0.1", "--port", "$Port"
    ) -WindowStyle Hidden -PassThru
    $health = $null
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        try {
            $health = Invoke-RestMethod "http://127.0.0.1:$Port/api/health"
            break
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }
    if ($null -eq $health -or $health.status -ne "ok") {
        throw "packaged Web server health check failed"
    }
    $rootPage = Invoke-WebRequest "http://127.0.0.1:$Port/"
    if ($rootPage.StatusCode -ne 200 -or $rootPage.Content -notmatch "<html") {
        throw "packaged frontend root check failed"
    }

    $receipt = [ordered]@{
        wheel = $wheel.Name
        python = (& $python --version | Out-String).Trim()
        demo_evidence = $init.demo.evidence
        demo_claims = $init.demo.claims
        demo_relations = $init.demo.relations
        listed_claims = $claims.Count
        recall_claims = $recall.claim_count
        web_health = $health.status
        web_root = $rootPage.StatusCode
        mcp_protocol = "initialize/list-11/call-read"
        shadow_root = $shadowRoot
        artifact_root = $artifactRoot
        data_dir = $dataDir
    }
    $receiptPath = Join-Path $workPath "dogfood-receipt.json"
    $receipt | ConvertTo-Json | Set-Content -Encoding utf8 $receiptPath
    $receipt | ConvertTo-Json
} finally {
    if ($null -ne $server -and -not $server.HasExited) {
        Stop-Process -Id $server.Id -Force
    }
    foreach ($name in $managedEnvNames) {
        [Environment]::SetEnvironmentVariable($name, $originalEnv[$name], "Process")
    }
    Set-Location $originalLocation
}
