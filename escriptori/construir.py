"""Construeix l'Espai Rebost per a Windows.

    .venv\\Scripts\\python.exe escriptori\\construir.py

1. recull els fitxers d'estil (collectstatic) a estatics_recollits/
2. crea la icona i la informació de versió de l'exe a build/
3. PyInstaller -> dist/EspaiRebost/ (EspaiRebost.exe, EspaiRebost-ordres.exe i _internal/)
4. Inno Setup  -> dist/EspaiRebost-Setup-<versió>.exe (si està instal·lat; si no, se salta)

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
