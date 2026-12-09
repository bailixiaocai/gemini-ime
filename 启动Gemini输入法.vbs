Set WshShell = CreateObject("WScript.Shell")
strDir = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = strDir

exePath = strDir & "\dist\GeminiIME\GeminiIME.exe"
If CreateObject("Scripting.FileSystemObject").FileExists(exePath) Then
    WshShell.Run """" & exePath & """", 0, False
Else
    WshShell.Run "pythonw """ & strDir & "\main.py""", 0, False
End If
