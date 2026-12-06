# FitnessOS developer commands (Windows PowerShell). Unix: ./scripts/dev.sh <command>
# Usage: .\scripts\dev.ps1 <command>
param([Parameter(Position = 0)][string]$Command = "help")

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$env:COREPACK_ENABLE_DOWNLOAD_PROMPT = "0"

function Invoke-Step([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe $($Arguments -join ' ') failed with exit code $LASTEXITCODE" }
}

switch ($Command) {
    "setup" {
        if (-not (Test-Path ".env")) { Copy-Item ".env.example" ".env"; Write-Host "Created .env from .env.example - change the passwords." }
        if (-not (Test-Path "backend/.env")) { Copy-Item "backend/.env.example" "backend/.env"; Write-Host "Created backend/.env" }
        Push-Location backend; Invoke-Step uv @("sync"); Pop-Location
        Push-Location frontend; Invoke-Step corepack @("pnpm", "install"); Pop-Location
    }
    "up"      { Invoke-Step docker @("compose", "up", "-d", "--build"); Invoke-Step docker @("compose", "ps") }
    "infra"   { Invoke-Step docker @("compose", "up", "-d", "postgres", "redis", "storage", "migrate") }
    "down"    { Invoke-Step docker @("compose", "down") }
    "logs"    { Invoke-Step docker @("compose", "logs", "-f", "--tail", "200") }
    "migrate" { Invoke-Step docker @("compose", "run", "--rm", "migrate") }
    "revision" {
        $msg = Read-Host "Migration message"
        Invoke-Step docker @("compose", "run", "--rm", "migrate", "alembic", "revision", "--autogenerate", "-m", $msg)
    }
    "seed-demo" { Invoke-Step docker @("compose", "run", "--rm", "migrate", "python", "-m", "app.scripts.seed_demo") }
    "create-admin" {
        $email = Read-Host "Admin email"
        $name = Read-Host "Admin full name"
        Invoke-Step docker @("compose", "run", "--rm", "-it", "migrate", "python", "-m", "app.scripts.create_platform_admin", "--email", $email, "--name", $name)
    }
    "api"     { Push-Location backend; Invoke-Step uv @("run", "uvicorn", "app.main:app", "--reload", "--port", "8000"); Pop-Location }
    "web"     { Push-Location frontend; Invoke-Step corepack @("pnpm", "dev"); Pop-Location }
    "lint" {
        Push-Location backend
        Invoke-Step uv @("run", "ruff", "check", ".")
        Invoke-Step uv @("run", "ruff", "format", "--check", ".")
        Invoke-Step uv @("run", "mypy", "app", "tests")
        Pop-Location
        Push-Location frontend
        Invoke-Step corepack @("pnpm", "lint")
        Invoke-Step corepack @("pnpm", "typecheck")
        Pop-Location
    }
    "test" {
        Push-Location backend; Invoke-Step uv @("run", "pytest", "-q"); Pop-Location
        Push-Location frontend; Invoke-Step corepack @("pnpm", "test"); Pop-Location
    }
    "test-integration" {
        Invoke-Step docker @("compose", "exec", "-T", "-e", "FOS_INTEGRATION=1", "api", "pytest", "-q", "-p", "no:cacheprovider")
    }
    "e2e"     { Push-Location frontend; Invoke-Step corepack @("pnpm", "e2e"); Pop-Location }
    "typegen" {
        Push-Location backend; Invoke-Step uv @("run", "python", "-m", "app.scripts.export_openapi", "openapi.json"); Pop-Location
        Push-Location frontend; Invoke-Step corepack @("pnpm", "typegen"); Pop-Location
    }
    default {
        Write-Host @"
FitnessOS dev commands:
  setup             create .env files, install backend + frontend dependencies
  up | down | logs  full Docker stack (http://localhost:8080)
  infra             only postgres, redis, storage (+ migrations) for host-side development
  api | web         run API (port 8000) / Next.js (port 3000) on the host with hot reload
  migrate           apply migrations          revision   autogenerate a migration
  seed-demo         demo gyms + one account per role (dev only)
  create-admin      create/promote a platform admin (prompts for email, name, password)
  lint | test       all linters / unit tests  test-integration  backend tests against the stack
  e2e               Playwright against the stack
  typegen           export OpenAPI and regenerate frontend API types
"@
    }
}
