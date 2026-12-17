"""Construeix l'Espai Rebost per a Windows.

    .venv\\Scripts\\python.exe escriptori\\construir.py

1. recull els fitxers d'estil (collectstatic) a estatics_recollits/
2. crea la icona i la informació de versió de l'exe a build/
3. PyInstaller -> dist/EspaiRebost/ (EspaiRebost.exe, EspaiRebost-ordres.exe i _internal/)
4. comprova que tots els DLL que el programa necessita hi són (o són de Windows): si no, s'atura.
   Així no es publica mai un programa que només funciona a l'ordinador on s'ha construït.
5. Inno Setup  -> dist/EspaiRebost-Setup-<versió>.exe (si està instal·lat; si no, se salta)

Cal: pip install -r requirements.txt -r requirements-construccio.txt  i, per a l'instal·lador,
Inno Setup 6 (https://jrsoftware.org). A GitHub tot això ho fa sol el flux «publicar.yml».
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ARREL = Path(__file__).resolve().parent.parent
ESCRIPTORI = ARREL / "escriptori"
BUILD = ARREL / "build"
DIST = ARREL / "dist"

sys.path.insert(0, str(ARREL))
sys.path.insert(0, str(ESCRIPTORI))
from rebost import __version__ as VERSIO  # noqa: E402

VERSIO_EXE = """VSVersionInfo(
  ffi=FixedFileInfo(filevers=({v}, 0), prodvers=({v}, 0), mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040304B0', [
      StringStruct('CompanyName', 'Gelida Solidària'),
      StringStruct('FileDescription', 'Espai Rebost'),
      StringStruct('FileVersion', '{versio}'),
      StringStruct('ProductName', 'Espai Rebost'),
      StringStruct('ProductVersion', '{versio}')])]),
    VarFileInfo([VarStruct('Translation', [0x0403, 1200])])]
)
"""


def pas(text):
    print(f"\n==> {text}", flush=True)


# DLL que formen part de Windows (no cal portar-los). Qualsevol altre ha de ser dins del programa.
DLLS_DE_WINDOWS = {
    "advapi32.dll", "bcrypt.dll", "bcryptprimitives.dll", "comctl32.dll", "comdlg32.dll", "crypt32.dll",
    "dnsapi.dll", "dwmapi.dll", "gdi32.dll", "imm32.dll", "iphlpapi.dll", "kernel32.dll", "msvcrt.dll",
    "mswsock.dll", "ncrypt.dll", "netapi32.dll", "ntdll.dll", "ole32.dll", "oleaut32.dll", "propsys.dll",
    "psapi.dll", "rpcrt4.dll", "secur32.dll", "setupapi.dll", "shell32.dll", "shlwapi.dll", "user32.dll",
    "userenv.dll", "uxtheme.dll", "version.dll", "winmm.dll", "ws2_32.dll", "wtsapi32.dll",
}
BINARIS = (".dll", ".pyd", ".exe")


def _importats(fitxer: Path) -> dict:
    """{nom del dll: {funcions}} que importa un fitxer .exe/.dll/.pyd."""
    import pefile
    pe = pefile.PE(str(fitxer), fast_load=True)
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
                                           pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"]])
    resultat = {}
    for atribut in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT"):
        for entrada in getattr(pe, atribut, []):
            noms = {i.name.decode() for i in entrada.imports if i.name}
            resultat.setdefault(entrada.dll.decode().lower(), set()).update(noms)
    pe.close()
    return resultat


def afegeix_python3t(programa: Path):
    """cryptography (i altres paquets «abi3t») carreguen python3t.dll: un DLL petit que només redirigeix
    a python3XX.dll. El Python de python.org el porta, però el de GitHub no. Si falta, se substitueix per
    python3.dll, que redirigeix al mateix lloc, després de comprovar que té totes les funcions que calen."""
    import pefile
    interna = programa / "_internal"
    if (interna / "python3t.dll").exists():
        return
    cal = set()
    for f in programa.rglob("*"):
        if f.suffix.lower() in BINARIS:
            cal |= _importats(f).get("python3t.dll", set())
    if not cal:
        return
    origen = Path(sys.base_prefix) / "python3.dll"
    pe = pefile.PE(str(origen))
    exportades = {s.name.decode() for s in pe.DIRECTORY_ENTRY_EXPORT.symbols if s.name}
    desti = {s.forwarder.decode().split(".")[0].lower() + ".dll"
             for s in pe.DIRECTORY_ENTRY_EXPORT.symbols if s.forwarder}
    pe.close()
    falten = cal - exportades
    if falten:
        sys.exit(f"python3.dll no té {len(falten)} funcions que calen de python3t.dll: {sorted(falten)[:10]}")
    if not all((interna / d).exists() for d in desti):
        sys.exit(f"python3.dll redirigeix a {desti}, que no és dins del programa.")
    shutil.copy2(origen, interna / "python3t.dll")
    print(f"S'ha afegit python3t.dll (còpia de python3.dll, {len(cal)} funcions comprovades).")


def comprova_dlls(programa: Path):
    """Atura la construcció si algun fitxer necessita un DLL que no és ni al programa ni a Windows."""
    dins = {f.name.lower() for f in programa.rglob("*") if f.suffix.lower() in BINARIS}
    falten = {}
    for f in programa.rglob("*"):
        if f.suffix.lower() not in BINARIS:
            continue
        for dll in _importats(f):
            if dll in dins or dll in DLLS_DE_WINDOWS or dll.startswith(("api-ms-win-", "ext-ms-")):
                continue
            falten.setdefault(dll, []).append(f.name)
    if falten:
        detall = "\n".join(f"  {dll}  (el necessita {', '.join(sorted(qui)[:3])})" for dll, qui in sorted(falten.items()))
        sys.exit(f"\nFalten DLL al programa: no funcionaria en un altre ordinador.\n{detall}")
    print(f"DLL comprovats: tots hi són ({len(dins)} fitxers).")


def troba_iscc():
    candidats = [os.environ.get("ISCC", ""), shutil.which("ISCC") or "",
                 r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe", r"C:\Program Files\Inno Setup 6\ISCC.exe",
                 str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe")]
    return next((c for c in candidats if c and Path(c).is_file()), None)


def main():
    print(f"Espai Rebost {VERSIO}")
    for carpeta in (BUILD, DIST / "EspaiRebost"):
        shutil.rmtree(carpeta, ignore_errors=True)
    BUILD.mkdir(parents=True)

    pas("Fitxers d'estil (collectstatic)")
    with tempfile.TemporaryDirectory() as temp:
        entorn = {**os.environ, "DJANGO_SETTINGS_MODULE": "configuracio.settings", "REBOST_DADES": temp,
                  "REBOST_DEPURACIO": "0"}
        subprocess.run([sys.executable, "manage.py", "collectstatic", "--noinput", "--clear", "-v", "0"],
                       cwd=ARREL, env=entorn, check=True)

    pas("Icona i versió de l'exe")
    from icona import desa_ico
    desa_ico(BUILD / "icona.ico")
    numeros = ", ".join(VERSIO.split(".")[:3])
    (BUILD / "versio_exe.txt").write_text(VERSIO_EXE.format(v=numeros, versio=VERSIO), encoding="utf-8")

    pas("PyInstaller")
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                    "--distpath", str(DIST), "--workpath", str(BUILD / "pyinstaller"),
                    str(ESCRIPTORI / "EspaiRebost.spec")], cwd=ARREL, check=True)
    programa = DIST / "EspaiRebost"

    pas("Comprovació dels DLL")
    afegeix_python3t(programa)
    comprova_dlls(programa)
    mida = sum(f.stat().st_size for f in programa.rglob("*") if f.is_file()) / 1e6
    print(f"Fet: {programa} ({mida:.0f} MB)")

    iscc = troba_iscc()
    if not iscc:
        print("\nNo s'ha trobat Inno Setup (ISCC.exe): no es fa l'instal·lador.")
        return
    pas("Instal·lador (Inno Setup)")
    subprocess.run([iscc, "/Q", f"/DVersio={VERSIO}", str(ESCRIPTORI / "installador.iss")], cwd=ESCRIPTORI,
                   check=True)
    instal = DIST / f"EspaiRebost-Setup-{VERSIO}.exe"
    print(f"Fet: {instal} ({instal.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
