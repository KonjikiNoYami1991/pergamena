# Installing and updating Pergamena on a Windows PC

[Italiano](../it/windows-setup.md) · [MSI for many PCs](windows-msi.md) · [README](../../README.md)

`Pergamena-<version>-windows-x64-setup.exe` installs Pergamena and also updates it. Download it from the
[Releases page](https://github.com/KonjikiNoYami1991/pergamena/releases/latest) and open it. It needs 64-bit Windows 10
version 1809 or later, or Windows 11.

**The file is not digitally signed.** The first time, SmartScreen shows a warning: choose "More info", then "Run
anyway". To check the download, compare `Get-FileHash <file>` in PowerShell with the line in `SHA256SUMS`.

## For the whole computer, or only for me

It is the first question the setup asks.

| | For the whole computer (suggested) | Only for me |
|---|---|---|
| Administrator rights | needed | not needed |
| Who can use it | everyone with an account on the PC | you |
| Folder | `C:\Program Files\Pergamena` | `%LOCALAPPDATA%\Programs\Pergamena` |

The setup then asks whether to register Pergamena for the [files it opens](windows-msi.md#types-of-file), so that it appears
under "Open with" and in Default apps, and whether to put an icon on the desktop. It speaks Italian, English, French, German, Spanish and Brazilian Portuguese, following Windows.

Windows does not let a setup choose the default program for you. On its last page the setup can open the right page of
Settings; you find it later under Settings > Apps > Default apps > Pergamena.

## Updating

Download the new setup and open it. It finds the installed copy, keeps your previous choices and replaces the program.
Preferences are not touched. Pergamena does not look for new versions by itself.

To move from "only for me" to "for the whole computer", or back, uninstall first. Preferences are kept.

## Removing

Settings > Apps > Pergamena. Your preferences stay in `%APPDATA%\Pergamena`, the log and the downloaded OCR languages in
`%LOCALAPPDATA%\Pergamena`; delete those folders if you no longer want them. Close Pergamena first: while it is open, the
uninstaller does not start.

## If another copy is already there

| On the computer | What the setup does |
|---|---|
| a copy made by `install.ps1`, installing only for you | replaces it and keeps the preferences; if Pergamena is open, it asks you to close it |
| a copy only for you, installing for the whole computer | warns that you would have two |
| a copy for the whole computer, installing only for you | asks for confirmation |
| the MSI, installing for the whole computer | stops: update with a newer MSI |
| the portable folder | ignores it: delete it if you no longer need it |

After that, `install.ps1` does not write over a copy made by the setup.

## Silent installation

```bat
Pergamena-<version>-windows-x64-setup.exe /CURRENTUSER /VERYSILENT /SUPPRESSMSGBOXES /NORESTART
```

| Option | Meaning |
|---|---|
| `/CURRENTUSER` | only for the current user |
| `/ALLUSERS` | for the whole computer; run it from an administrator prompt |
| `/SILENT` | shows only the progress |
| `/VERYSILENT` | shows nothing |
| `/SUPPRESSMSGBOXES` | answers messages by itself, with the cautious choice |
| `/NORESTART` | never restarts the computer |
| `/TASKS="assoc,desktop"` | `assoc`: registration for the files it opens; `desktop`: icon on the desktop. `/TASKS=""` for neither |
| `/DIR="D:\Programs\Pergamena"` | another folder, used only by Pergamena |
| `/LANG=en` | language of the setup: `en`, `it`, `fr`, `de`, `es`, `pt` |
| `/LOG="C:\path\setup.log"` | writes a log |

Without `/CURRENTUSER` or `/ALLUSERS`, an update uses the mode of the installed copy, and a first installation is for the whole
computer. Exit code `0` means done; any other
code means that Pergamena was not installed. The full list is in the
[Inno Setup documentation](https://jrsoftware.org/ishelp/topic_setupcmdline.htm).

Silent removal: run `unins000.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART` in Pergamena's folder.

## What has been tested

On a GitHub Windows machine, at every change to the installers: silent installation in both modes, update, removal,
replacement of the `install.ps1` copy, and the program's self-check after each installation.
On a Windows 11 PC also an update while Pergamena was open: the setup closes it, and does not open it again.

Not tested: screen readers in the wizard, and Windows on ARM.
