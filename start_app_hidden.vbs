Set shell = CreateObject("WScript.Shell")
projectDir = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
command = "cmd /c cd /d """ & projectDir & """ && python main.py init && python -m streamlit run app.py --server.port 8501"
shell.Run command, 0, False
