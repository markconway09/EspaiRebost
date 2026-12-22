# Especificació de PyInstaller. No l'executeu directament: feu servir escriptori/construir.py,
# que abans recull els fitxers d'estil i crea la icona.
#
# Resultat: dist/EspaiRebost/ amb dos programes que comparteixen la carpeta _internal:
#   EspaiRebost.exe         sense finestra (icona al costat del rellotge)
#   EspaiRebost-ordres.exe  amb finestra de text, per a les ordres (còpia, contrasenya...)

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ARREL = Path(SPECPATH).parent
CONSTRUCCIO = ARREL / "build"

# El codi del programa va com a mòduls (perquè PyInstaller hi trobi totes les dependències) i també
# com a fitxers: Django hi busca les plantilles, les migracions i les ordres a la carpeta de cada app.
dades = [
    (str(ARREL / "rebost"), "rebost"),
    (str(ARREL / "configuracio"), "configuracio"),
    (str(ARREL / "estatics_recollits"), "estatics_recollits"),
]
dades += collect_data_files("django", include_py_files=True)

moduls = (collect_submodules("rebost") + collect_submodules("configuracio")
          + collect_submodules("django") + collect_submodules("waitress") + collect_submodules("whitenoise") + collect_submodules("truststore")
          + ["pystray._win32", "icona", "inici_windows"])

a = Analysis(
    [str(ARREL / "escriptori" / "inici.py")],
    pathex=[str(ARREL), str(ARREL / "escriptori")],
    datas=dades,
    hiddenimports=moduls,
    excludes=["tkinter", "PyInstaller", "pytest", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)

comu = dict(debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
            icon=str(CONSTRUCCIO / "icona.ico"), version=str(CONSTRUCCIO / "versio_exe.txt"))

programa = EXE(pyz, a.scripts, [], exclude_binaries=True, name="EspaiRebost", console=False, **comu)
ordres = EXE(pyz, a.scripts, [], exclude_binaries=True, name="EspaiRebost-ordres", console=True, **comu)

COLLECT(programa, ordres, a.binaries, a.datas, strip=False, upx=False, name="EspaiRebost")
