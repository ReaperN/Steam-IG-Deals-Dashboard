$mainScript = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..\main.py")).Path
$options = @(
    "--profile", "--profile-url", "--output", "--country", "--currency",
    "--no-gui", "--include-best-price", "--help"
)

$completer = {
    param($wordToComplete, $commandAst, $cursorPosition)

    $elements = $commandAst.CommandElements
    if ($elements.Count -lt 2 -or
        $elements[1] -isnot [System.Management.Automation.Language.StringConstantExpressionAst] -or
        -not $wordToComplete.StartsWith("--")) {
        return
    }

    $scriptPath = Resolve-Path -LiteralPath $elements[1].Value -ErrorAction SilentlyContinue
    if ($null -eq $scriptPath -or $scriptPath.Path -ne $mainScript) {
        return
    }

    $options | Where-Object { $_.StartsWith($wordToComplete, [StringComparison]::OrdinalIgnoreCase) }
}.GetNewClosure()

Register-ArgumentCompleter -Native -CommandName python, python.exe -ScriptBlock $completer
