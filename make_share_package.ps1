$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Dist = Join-Path $Root "dist"
$Stage = Join-Path $Dist "xiaojimao_literature_manager_share"
$Zip = Join-Path $Dist "xiaojimao_literature_manager_share.zip"

if (Test-Path $Stage) {
  Remove-Item -LiteralPath $Stage -Recurse -Force
}
New-Item -ItemType Directory -Path $Stage | Out-Null

$excludeDirs = @(
  ".git",
  ".venv",
  "venv",
  "env",
  "__pycache__",
  ".pytest_cache",
  "library",
  "incoming_papers",
  "exports",
  "dist"
)
$excludeFiles = @(
  ".env",
  "literature.db",
  "*.pyc",
  "*.pyo",
  "*.zip"
)

Get-ChildItem -LiteralPath $Root -Force -Recurse | ForEach-Object {
  $relative = $_.FullName.Substring($Root.Length).TrimStart("\")
  if (-not $relative) {
    return
  }
  $parts = $relative -split "[\\/]+"
  foreach ($part in $parts) {
    if ($excludeDirs -contains $part -or $part -like "backup_before_fixes_*") {
      return
    }
  }
  if (-not $_.PSIsContainer) {
    foreach ($pattern in $excludeFiles) {
      if ($_.Name -like $pattern) {
        return
      }
    }
  }

  $destination = Join-Path $Stage $relative
  if ($_.PSIsContainer) {
    New-Item -ItemType Directory -Path $destination -Force | Out-Null
  } else {
    New-Item -ItemType Directory -Path (Split-Path -Parent $destination) -Force | Out-Null
    Copy-Item -LiteralPath $_.FullName -Destination $destination -Force
  }
}

$emptyDirs = @(
  "library",
  "library\papers",
  "library\texts",
  "library\sections",
  "library\summaries",
  "library\figures",
  "library\figure_boards",
  "library\translations",
  "library\reviews",
  "library\tasks",
  "incoming_papers",
  "exports"
)
foreach ($dir in $emptyDirs) {
  New-Item -ItemType Directory -Path (Join-Path $Stage $dir) -Force | Out-Null
}

if (Test-Path $Zip) {
  Remove-Item -LiteralPath $Zip -Force
}
Compress-Archive -Path (Join-Path $Stage "*") -DestinationPath $Zip -Force
Remove-Item -LiteralPath $Stage -Recurse -Force

Write-Host "Share package created: $Zip"
Write-Host "Excluded: .env, literature.db, PDFs, chats, translation cache, and exports."
