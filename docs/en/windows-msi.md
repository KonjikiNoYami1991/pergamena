# Installing Pergamena on many Windows PCs (MSI)

[Italiano](../it/windows-msi.md) · [Setup for a single PC](windows-setup.md) · [README](../../README.md)

`Pergamena-<version>-windows-x64.msi` installs Pergamena for every user of the computer. It is meant for Group
Policy (GPO), startup scripts, Intune or `msiexec`. For a single PC the [setup](windows-setup.md) is easier: it has a
wizard, and it can install without administrator rights.

- [Before you start](#before-you-start)
- [Parameters](#parameters)
- [Group Policy, without parameters](#group-policy-without-parameters)
- [Group Policy, with parameters](#group-policy-with-parameters)
- [Startup script, or msiexec by hand](#startup-script-or-msiexec-by-hand)
- [Updating](#updating)
- [Removing](#removing)
- [Types of file](#types-of-file)
- [Making Pergamena the default PDF program](#making-pergamena-the-default-pdf-program)
- [Other settings, from the registry](#other-settings-from-the-registry)
- [If another copy is already there](#if-another-copy-is-already-there)
- [When something goes wrong](#when-something-goes-wrong)
- [What has been tested](#what-has-been-tested)

## Before you start

- 64-bit Windows 10 version 1809 or later, Windows 11, or Windows Server 2019 or later. There is no 32-bit package.
- It always installs for the whole computer, so it needs administrator rights. Group Policy has them already.
- **The package is not digitally signed.** Group Policy and `msiexec /qn` install it without asking. If you open the
  file by hand, Windows shows "Unknown publisher", and SmartScreen may stop a downloaded copy. AppLocker or App
  Control rules that only accept signed files will block it: you would need a rule based on the file hash, which
  changes with each version. Compare the file with `SHA256SUMS` on the release page before you put it on a share.
- The package has no wizard. Opened with a double click, it installs with the default options.
- The installer's own messages are in English. Pergamena itself follows each user's Windows language (Italian,
  English, French, German, Spanish, Portuguese).

## Parameters

All are optional. Names must be written in capitals.

| Property | Values | If you leave it out |
|---|---|---|
| `INSTALLFOLDER` | full path of a folder used only by Pergamena | `C:\Program Files\Pergamena` |
| `STARTMENUSHORTCUT` | `1` yes, `0` no | `1` |
| `DESKTOPSHORTCUT` | `1` yes, `0` no; the icon is for all users | `0` |
| `FILEASSOC` | `1` registers Pergamena for every [type of file it opens](#types-of-file): "Open with" and Default apps; `0` does not | `1` |
| `APPLANGUAGE` | `it`, `en`, `fr`, `de`, `es`, `pt`: the language Pergamena starts in | follows each user's Windows |
| `VERIFYONLINE` | `1` or `0`: whether signature verification may use the network (Trusted List, OCSP, CRL) | `1` |

`APPLANGUAGE` and `VERIFYONLINE` are starting values, not locks: whoever changes them in Pergamena's settings keeps
their own choice.

The package remembers the parameters. An update without parameters uses those of the previous installation; a
parameter given again replaces the old one.

## Group Policy, without parameters

Use this if the default options are fine.

1. Put the MSI in a shared folder that **the computers** can read. The installation runs at startup, before anyone
   signs in, so the computer account needs access: give *Domain Computers* read permission both on the share and on the
   folder.
2. In *Group Policy Management* create a GPO and link it to the organisational unit that holds the computers.
3. Edit it: **Computer Configuration > Policies > Software Settings > Software installation**, right click, **New >
   Package**. Type the network path, `\\server\share\Pergamena-<version>-windows-x64.msi`, not a local one such as
   `C:\…` or `D:\…`.
4. Choose **Assigned**.
5. Restart a test computer. Two restarts may be needed: with Windows' default fast logon, the first one only notices
   the new package ([Microsoft](https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-server-2012-R2-and-2012/jj573586(v=ws.11))).
   Use *Restart*, not *Shut down*: with fast startup, shutting down is not a full shutdown.

To have it installed at the first restart, enable **Computer Configuration > Policies > Administrative Templates >
System > Logon > Always wait for the network at computer startup and logon**. Startup becomes slower.

Use the computer side of the policy. The package installs for the whole computer, and the user side is not supported.

## Group Policy, with parameters

Group Policy has no field for the command line, so `DESKTOPSHORTCUT=1` cannot be written there. The parameters travel
in a transform, a small `.mst` file that goes with the MSI.

**1. Create the transform.** Download
[`New-PergamenaTransform.ps1`](../../packaging/windows/New-PergamenaTransform.ps1), also attached to each release, and
in PowerShell, on any Windows PC:

```powershell
powershell -ExecutionPolicy Bypass -Command "& .\New-PergamenaTransform.ps1 -Msi .\Pergamena-<version>-windows-x64.msi -Mst .\pergamena.mst -Property @{ DESKTOPSHORTCUT = '1'; APPLANGUAGE = 'it' }"
```

The script installs nothing and does not modify the MSI. If you already use Orca or another MSI editor, you get the same
result by adding rows to the `Property` table.

**2. Put `pergamena.mst` in the same shared folder** as the MSI.

**3. Add the package with the Advanced option.** Same steps as above, but at step 4 choose **Advanced** instead of
*Assigned*. In the window that opens go to the **Modifications** tab, **Add**, and pick the `.mst` by its network path.
Press **OK** only now: after that the transform can no longer be added or changed
([Microsoft](https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-server-2008-R2-and-2008/cc754879(v=ws.10))).
To correct it you must add the package again, or wait for the next version.

The same `.mst` also works with later versions of Pergamena. Keep it on the share, where Windows may look for it again.

## Startup script, or msiexec by hand

`msiexec` does accept parameters:

```bat
msiexec /i "\\server\share\Pergamena-<version>-windows-x64.msi" /qn /norestart DESKTOPSHORTCUT=1 APPLANGUAGE=it /l*v "C:\Windows\Temp\pergamena-msi.log"
```

| Option | Meaning |
|---|---|
| `/i` | install, or update if an older version is there |
| `/qn` | no window; `/qb` shows a progress bar |
| `/norestart` | never restart the computer |
| `/l*v "file"` | write a detailed log |
| `TRANSFORMS="file.mst"` | use a transform instead of writing the parameters |

Quote values with spaces: `INSTALLFOLDER="D:\Programs\Pergamena"`. Exit codes: `0` done, `3010` done but a restart is
needed, `1603` failed (also when a newer version is already installed), `1618` another installation is running.

As a startup script (**Computer Configuration > Policies > Windows Settings > Scripts > Startup**) it has to avoid
installing again at every start. Save this as `pergamena.cmd` and change the first two lines:

```bat
set VERSION=0.16.0
set SHARE=\\server\share
for /f "tokens=3" %%v in ('reg query "HKLM\Software\Pergamena\Install" /v Version /reg:64 2^>nul ^| find "Version"') do if "%%v"=="%VERSION%" exit /b 0
msiexec /i "%SHARE%\Pergamena-%VERSION%-windows-x64.msi" /qn /norestart DESKTOPSHORTCUT=1 /l*v "%SystemRoot%\Temp\pergamena-msi.log"
exit /b %errorlevel%
```

Pick one way for each computer, either the software installation policy or the script, not both.

## Updating

**With Group Policy.** Copy the new MSI to the share next to the old one, without overwriting it. In the same GPO add
the new package as you did the first time, with the same `.mst` if you use one. Then open its **Properties >
Upgrades**: if the old package is not already listed, **Add** it and choose **Package can upgrade over the existing
package** ([Microsoft](https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-server-2008-R2-and-2008/cc732892(v=ws.10))).
At the next restart the computers move to the new version.

**With msiexec or a script.** Run the new MSI. The old version is removed in the same operation, and if something fails
Windows puts it back.

A lower version never installs over a higher one. Users' preferences are kept.

**Changing a parameter** without changing version: uninstall, then install with the new values. For the language and
online verification you can also edit the [registry](#other-settings-from-the-registry).

## Removing

- **Group Policy:** right click on the package, **All Tasks > Remove**, then **Immediately uninstall the software from
  users and computers**. It happens at the next restart. Deleting the GPO does not uninstall anything.
- **By hand:** `msiexec /x "Pergamena-<version>-windows-x64.msi" /qn`, or Settings > Apps.

Each user's preferences stay in `%APPDATA%\Pergamena`, and the log and downloaded OCR languages in
`%LOCALAPPDATA%\Pergamena`.

## Types of file

With `FILEASSOC` left at `1`, Pergamena is registered as a program for the files it opens:

| ProgId | Extensions |
|---|---|
| `Pergamena.Documento` | pdf, xps, oxps, epub, mobi, fb2, cbz |
| `Pergamena.Firmato` | p7m, p7s, xml |
| `Pergamena.Immagine` | png, jpg, jpeg, tif, tiff, bmp, webp, gif, svg |
| `Pergamena.Testo` | txt, md, markdown, log |
| `Pergamena.Ufficio` | the Microsoft Office, LibreOffice and related formats, from doc and docx to odt and ods; opening them needs LibreOffice on the PC |

The full list is in [`tipi.json`](../../packaging/windows/tipi.json). `.key` and `.pub` are left out on purpose: most often
they are encryption or SSH keys, not Keynote and Publisher files. Registering does not change which program opens a file
with a double click, unless no other program was there for that type.

## Making Pergamena the default PDF program

The MSI adds Pergamena to the list of programs, but it cannot make it the default: Windows leaves that to the user, or to
a policy. The policy is **Computer Configuration > Policies > Administrative Templates > Windows Components > File
Explorer > Set a default associations configuration file**. It points to an XML file that the computers can read, such
as:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<DefaultAssociations Version="1">
  <Association Identifier=".pdf" ProgId="Pergamena.Documento" ApplicationName="Pergamena" Suggested="true" />
</DefaultAssociations>
```

Add a line for each extension you want, with its ProgId from the table above, for example `.p7m` with `Pergamena.Firmato`. It is applied when a user signs in, on computers
joined to a domain or to Microsoft Entra. On Windows 11 22H2 and later, `Suggested="true"` applies it once and then
leaves the choice to the user; without it, Windows applies it again at every sign-in
([Microsoft](https://learn.microsoft.com/en-us/windows/client-management/mdm/policy-csp-applicationdefaults)). It
needs `FILEASSOC` left at `1`.

## Other settings, from the registry

At startup Pergamena reads `HKEY_LOCAL_MACHINE\Software\Pergamena\Defaults` (64-bit view). Every value is the starting
point for a preference that the user has not changed yet. You can write them with **Computer Configuration > Preferences >
Windows Settings > Registry**, without reinstalling.

| Name | Type | Values |
|---|---|---|
| `language` | REG_SZ | `it`, `en`, `fr`, `de`, `es`, `pt` (what `APPLANGUAGE` writes) |
| `verify_online` | REG_SZ or REG_DWORD | `1`, `0` (what `VERIFYONLINE` writes) |
| `theme` | REG_SZ | `system`, `light`, `dark`, `contrast` |
| `convert_kind` | REG_SZ | format proposed when converting, for example `docx` or `odt` |
| `ocr_langs` | REG_SZ | OCR languages, for example `ita+eng` |
| `tsa_url` | REG_SZ | address of the timestamp service proposed when signing |
| `reopen_session` | REG_SZ or REG_DWORD | `1` reopens the last documents at startup |

The other names are in [`settings.py`](../../pergamena/settings.py), under `DEFAULTS`. Only the first two are covered by
the installer tests.

## If another copy is already there

| On the computer | What the MSI does |
|---|---|
| an older MSI version | replaces it |
| the setup, installed for the whole computer | removes it, then installs |
| a copy for a single user (setup or `install.ps1`) | leaves it alone: it belongs to that user, who would have two entries and would normally open their own. Ask them to remove it from Settings > Apps, or remove it with a logon script |

In the other direction, the setup refuses to install for the whole computer where the MSI is present.

To remove a single user's copy with a logon script (User Configuration > Policies > Windows Settings > Scripts > Logon):

```bat
rem copy made by the setup
if exist "%LOCALAPPDATA%\Programs\Pergamena\unins000.exe" "%LOCALAPPDATA%\Programs\Pergamena\unins000.exe" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART
rem copy made by install.ps1
if exist "%LOCALAPPDATA%\Programs\Pergamena\install.ps1" powershell -NoProfile -ExecutionPolicy Bypass -File "%LOCALAPPDATA%\Programs\Pergamena\install.ps1" -Uninstall
```

## When something goes wrong

1. On the PC, `gpresult /h report.html` from an administrator prompt tells whether the GPO reaches the computer.
2. In Event Viewer, *Windows Logs > System* and *Application*, look for the sources *Application Management Group Policy*
   and *MsiInstaller*.
3. Most failures are about access: the package was added with a local path, or *Domain Computers* cannot read the share.
4. Install by hand with `/l*v` and search the log for `return value 3`: the cause is just above it.
5. For more detail on the policy itself, Microsoft describes the
   [application management debug log](https://learn.microsoft.com/en-us/troubleshoot/windows-server/group-policy/troubleshoot-software-installations-debug-logging).

`C:\Program Files\Pergamena\pergamena.exe --selftest` checks that the installed program is complete; the exit code is `0`
if it is.

## What has been tested

On a GitHub Windows machine, at every change to the installers: silent installation, every parameter both on the command
line and through a transform, registration of every type of file, update with the parameters kept, refusal of a lower
version, replacement of the setup's copy, removal, and the program's self-check after each installation. The steps a computer policy takes are tried too: package and transform on a network
share, SYSTEM account, package first advertised and then installed, then the same for the update. On a Windows 11 PC,
the startup script above was run as SYSTEM twice: the second time it did not install again.

Not tested: distribution through a real domain policy, Intune, AppLocker and App Control, and Windows on ARM. The Group
Policy steps follow Microsoft's documentation. If something does not match,
[open an issue](https://github.com/KonjikiNoYami1991/pergamena/issues).
