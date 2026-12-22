# Informació tècnica

Notes per a qui manté el programa. La descripció del programa és al [README](README.md).

## Provar-ho des del codi

Cal Python 3.11 o més nou.

```bash
python -m venv .venv
.venv\Scripts\activate        # a Linux: source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py dades_demo   # NOMÉS per provar: crea famílies d'exemple, un catàleg de prova, estoc i usuaris
python manage.py runserver 0.0.0.0:8000
```

Obriu http://localhost:8000. Usuaris de prova (contrasenya `rebost2026`):

| Usuari | Rol |
|---|---|
| `admin` | Tot |
| `serveis` | Serveis Socials |
| `gestio` | Voluntariat amb estoc, informes i configuració |
| `voluntari` | Voluntariat |

- Proves automàtiques: `python manage.py test rebost`
- Buidar famílies, lliuraments i estoc (deixa el catàleg a 0): `python manage.py buidar_dades --confirmo`

Per fer-lo servir com a servidor des del codi (p. ex. a Linux): `python servidor.py`. Migra, recull els estils i serveix
al port 8000 (`REBOST_PORT` per canviar-lo). Les dades van a `dades/` o a la carpeta de `REBOST_DADES`.

## On és cada cosa (versió instal·lada)

| On | Què |
|---|---|
| `%LOCALAPPDATA%\Programs\EspaiRebost` | El programa. Les actualitzacions el substitueixen sencer. |
| `%LOCALAPPDATA%\EspaiRebost` | Les dades: `rebost.sqlite3`, `clau_xifratge.key`, `clau_secreta.txt`, `copies\`, `versio.txt`, `registre.txt` (el registre del programa). Les actualitzacions no les toquen. En desinstal·lar es pregunta si s'han d'esborrar (per defecte, no; cal confirmar-ho dues vegades). |

`EspaiRebost-ordres.exe` (a la carpeta del programa) executa qualsevol ordre de `manage.py`, i a més:
`copia` (còpia de seguretat) i `contrasenya` (canviar la d'un usuari).

## Regles del catàleg

- Catàleg inicial del document «CONTROL D'ESTOC punts global»: punts segons Diputació (poden tenir decimals, p. ex. 1,5) i
  dos màxims per producte. «-» al document = 0 (no en pot agafar).
- Per decidir si una família és petita o gran es compten les persones de 4 anys o més (els infants no).
  El llindar i si compten els infants es canvien a *Tauler › Tenda i límits*.

## Importar famílies d'un Excel

Es pot fer des del programa (Tauler › Importar i exportar) o amb l'ordre:

Del full «Directori Usuaris» (telèfon, «Cognom, Nom», menors 0-3, menors 4-12, adults, sèniors, punts, tècnic, observacions).
El nom suplent surt de la columna «Cognom, Nom 2» o, si no n'hi ha, del segon nom de «Cognom, Nom» (separat per «/» o «i»).
Si els punts són buits, s'hi posen els suggerits. Amb una versió nova de la llista, les famílies que ja hi són (mateix nom o,
si ha canviat, mateix telèfon) s'actualitzen i les noves s'afegeixen; les que ja no hi surten només s'avisen.

```bash
python manage.py importar_families "Registre.xlsx" --simulacio          # només mostra què faria
python manage.py importar_families "Registre.xlsx"
python manage.py importar_families "Registre.xlsx" --recalcular-punts   # i a més posa a tothom els punts dels trams
```

(A la versió instal·lada: `EspaiRebost-ordres.exe importar_families ...`)

## Còpies de seguretat

```bash
EspaiRebost-ordres.exe copia                        # versió instal·lada
EspaiRebost-ordres.exe copia_seguretat --desti E:/  # a un llapis USB
python manage.py copia_seguretat                    # des del codi
```

Es poden programar cada nit amb el Programador de tasques de Windows. Per restaurar-ne una: atureu el programa i
substituïu `rebost.sqlite3` de la carpeta de dades pel fitxer de la còpia (cal la mateixa `clau_xifratge.key`).

**Tornar a una versió anterior**: instal·leu-la (l'instal·lador avisa que és més antiga), restaureu la còpia feta just
abans d'actualitzar i esborreu `versio.txt` de la carpeta de dades.

## Xifratge

Els camps personals de cada família es xifren amb Fernet (`rebost/xifratge.py`). El codi de l'expedient, els punts i les
dates no van xifrats (calen per obrir l'expedient i calcular els períodes). La clau es crea sola a `clau_xifratge.key`
(o es dona amb `REBOST_CLAU_XIFRATGE`).

## Estructura del codi

- `rebost/models.py`: dades i regles (punts, estoc, màxims)
- `rebost/views.py`, `vistes_gestio.py`, `vistes_serveis.py`, `vistes_tauler.py`, `vistes_configuracio.py`: pantalles
- `rebost/templates/rebost/`, `rebost/static/rebost/`: plantilles, estil i JavaScript
- `rebost/cites.py`: franges, calendari i programació de cites
- `rebost/permisos.py`: catàleg de permisos i rols
- `rebost/excel.py`: lectura i escriptura de fitxers Excel sense dependències
- `rebost/intercanvi.py`: exportar i importar famílies, categories i productes (Tauler › Importar i exportar)
- `rebost/copia_xifrada.py`: xifra i desxifra amb contrasenya el fitxer exportat (.rebost: scrypt + Fernet)
- `rebost/arrencada.py`: en engegar, còpia si ha canviat la versió, migracions, trams de punts i rols
  (no hi ha cap catàleg al codi: una instal·lació nova no té categories ni productes)
- `rebost/primera.py`: primera configuració (crear l'administrador o importar dades)
- `rebost/actualitzacions.py`: comprovar, descarregar, verificar i instal·lar versions noves
- `rebost/management/commands/`: ordres (`carregar_dades_inicials`, `dades_demo`, `buidar_dades`, `copia_seguretat`, `importar_families`)
- `escriptori/`: el programa de Windows (`inici.py`: servidor i icona; `inici_windows.py`: engegar amb Windows; `construir.py`: PyInstaller i Inno Setup;
  `installador.iss`; `signatura.py`: signatura de les actualitzacions)
- `.github/workflows/`: proves a cada canvi i publicació de versions

## Publicar una versió nova

1. Canvieu el número a `rebost/__init__.py` (p. ex. `1.1.0`) i pugeu el canvi.
2. Creeu i pugeu l'etiqueta: `git tag v1.1.0` i `git push origin v1.1.0`.
3. GitHub (*Actions › Publicar versió*) passa les proves, construeix l'instal·lador, el signa i el publica a *Releases*.
   Hi podeu editar les notes: són les que es veuen a *Tauler › Actualitzacions*.

Per construir-lo a mà: `pip install -r requirements-construccio.txt`, instal·leu [Inno Setup 6](https://jrsoftware.org/isinfo.php)
i executeu `python escriptori/construir.py` (resultat a `dist/`).

### Claus de signatura

- **Clau de les actualitzacions** (Ed25519): la pública és a `rebost/actualitzacions.py`. La privada és el secret
  `REBOST_CLAU_SIGNATURA` del repositori, i n'heu de guardar una còpia fora del projecte. **No la pugeu mai al repositori.**
  Si es perd: feu-ne una de nova (`python escriptori/signatura.py genera <carpeta>`), poseu la pública nova al codi i
  instal·leu a mà la primera versió signada amb la clau nova.
- **Certificat de Windows** (opcional): treu l'avís d'«editor desconegut». Poseu el `.pfx` en base64 al secret
  `CERTIFICAT_PFX_BASE64` i la contrasenya a `CERTIFICAT_CONTRASENYA`: el flux de publicació el fa servir sol.
