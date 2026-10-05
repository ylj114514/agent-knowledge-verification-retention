param([switch]$ProcessOnly)
$ErrorActionPreference = 'Stop'
$taskSecret = Read-Host '请输入模型 API 密钥（隐藏输入，不写入项目文件）' -AsSecureString
$taskPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($taskSecret)
try {
    $taskValue = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($taskPointer)
    if ([string]::IsNullOrWhiteSpace($taskValue)) { throw '密钥不能为空' }
    [Environment]::SetEnvironmentVariable('ENTERPRISE_AGENT_API_KEY', $taskValue, 'Process')
    if (-not $ProcessOnly) {
        [Environment]::SetEnvironmentVariable('ENTERPRISE_AGENT_API_KEY', $taskValue, 'User')
    }
    Write-Host '已设置 ENTERPRISE_AGENT_API_KEY；未打印密钥，未写入项目文件。'
    Write-Host '后续实验会从此标准环境变量读取。已有页面需要重新启动。'
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($taskPointer)
    Remove-Variable taskValue -ErrorAction SilentlyContinue
}
