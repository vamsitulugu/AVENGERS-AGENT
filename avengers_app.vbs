' Starts the AVENGERS app with no black console window. The desktop icon runs this.
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
sh.Run "cmd /c start_avengers_lab.bat", 0, False
