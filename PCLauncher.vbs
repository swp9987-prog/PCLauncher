Option Explicit

Dim fso, shell, scriptDir, pythonwPath, mainScript, cmd
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
pythonwPath = scriptDir & "\.venv\Scripts\pythonw.exe"
mainScript = scriptDir & "\main.py"

If Not fso.FileExists(pythonwPath) Then
    MsgBox "Python .venv environment was not found." & vbCrLf & _
           "Please run PCLauncher.bat once to initialize .venv automatically.", _
           vbExclamation, "PCLauncher"
    WScript.Quit 1
End If

If Not fso.FileExists(mainScript) Then
    MsgBox "main.py was not found in: " & scriptDir, vbCritical, "PCLauncher"
    WScript.Quit 1
End If

shell.CurrentDirectory = scriptDir
cmd = """" & pythonwPath & """ """ & mainScript & """"
shell.Run cmd, 0, False
