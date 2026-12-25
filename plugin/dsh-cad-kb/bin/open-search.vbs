' Launch the local search app without showing a console window.
' ASCII-only on purpose. The desktop shortcut targets wscript.exe with this file.

Dim shell, state, launcher, command
Set shell = CreateObject("WScript.Shell")
state = shell.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\dsh-cad-kb"
launcher = state & "\bin\open-search.ps1"
command = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File """ & launcher & """"
shell.Run command, 0, False
