# Espai Rebost · Gelida Solidària

Programa de gestió de l'estoc i dels habitatges de l'Espai Rebost. Funciona en un
ordinador-servidor dins del local, **sense internet**: les tauletes s'hi connecten
pel WiFi i el fan servir des del navegador (no cal instal·lar res a les tauletes).

## Què fa

| Qui | Què |
|---|---|
| **Serveis Socials** | Expedients d'habitatge: noms, adults / sèniors / nens / infants, halal, celíac, lactosa, al·lèrgies, punts per període, periodicitat, data de revisió. |
| **Gestió de l'Espai Rebost** | Categories i productes (codi, unitat, punts, màxim per habitatge petit/gran), entrades d'estoc, recomptes d'inventari, informes, configuració. |
| **Voluntariat de tenda** | Obrir l'expedient (escrivint el codi o cercant el nom), acompanyar la persona amb la tauleta i marcar els productes. |

En marcar cada producte, el programa automàticament:

1. **descompta els punts** de l'habitatge,
2. **comprova l'estoc** (en finalitzar el lliurament, el descompta),
3. **recorda el màxim d'unitats per habitatge** (un màxim per a habitatges petits, 1-4 persones, i un altre per als grans): si se supera, avisa el voluntari però deixa afegir-lo.

També avisa si un producte no és apte (halal, gluten, lactosa, al·lèrgens).

Després dels lliuraments, a **Informes** es veu què s'esgota ràpidament, què surt poc,
què no té sortida i què cal comprar. Es poden descarregar fitxers CSV (s'obren amb
l'Excel) per enviar a l'Ajuntament o a Serveis Socials.

### Pantalles

| Pantalla | Per a què |
|---|---|
| **Tenda** | Obrir l'expedient i fer el lliurament amb la tauleta. |
| **Habitatges** | Llista de famílies amb filtres (revisió caducada, halal, celíac…), punts del període, fitxa de cada habitatge amb el seu historial, i formulari per crear-ne o editar-ne. |
| **Lliuraments** | Tots els lliuraments filtrats per dates, estat o habitatge. Cada lliurament té la seva pàgina amb els productes, els punts i l'opció d'anul·lar-lo. |
| **Estoc** | Nivell de cada producte amb barres de color, filtres per estat i categoria, entrada o recompte ràpid des de la mateixa llista, i fitxa de cada producte amb gràfic de sortides i historial. |
| **Informes** | Xifres del període, gràfics de lliuraments, unitats per categoria i productes més lliurats, i pestanyes amb què cal comprar, què s'esgota, què surt poc i què no surt. |
| **Serveis Socials** | Tauler propi: *Resum* (cites de la setmana, famílies sense cita, revisions, assistència), *Famílies* (expedients), *Revisions*, *Calendari* de cites, *Programar el mes* (una cita per a cada família d'un cop), *Horaris d'atenció* (dies, hores i cada quants minuts es proposa una hora; a cada hora s'hi poden posar totes les famílies que calgui), *Trams de punts* i *Exportar* (full Excel amb totes les famílies; a *Famílies* també hi ha el CSV). A la fitxa de cada família: les seves cites, «programar cites cada mes» (p. ex. el 2n dimarts a les 10:00 durant 12 mesos) i afegir-ne una sola. |
| **Calendari** (voluntariat) | Les famílies citades cada dia del mes, amb «Atendre» (obre la tenda) i «No s'ha presentat». A la pantalla de la tenda surten les citades d'avui. En finalitzar un lliurament, la cita del dia queda «atesa». |
| **Tauler d'administració** | Un espai a part amb menú propi: *Resum* (xifres i avisos), *General* (nom, color i mode fosc per defecte), *Tenda i límits*, *Famílies*, *Catàleg i estoc* (**categories**, orígens, informes), *Usuaris* (crear, rol, **permisos un per un**, contrasenyes, desactivar), *Còpies de seguretat* (fer-ne, descarregar-les), *Xifratge* (empremta i còpia de la clau), *Activitat* (qui ha fet què) i *Manteniment* (buidar dades). Cada persona només hi veu el que li permet el seu rol. |
| **Aparença** | Cada persona, sigui quin sigui el seu rol, tria al seu menú (*Més* al mòbil) si vol el mode **clar**, **fosc** o **automàtic** (com el dispositiu). Es desa al seu usuari; a la pantalla d'entrar es recorda el darrer triat a cada tauleta. |
| **Panell avançat** | El panell de Django (només administradors, des del tauler): per editar qualsevol taula o els permisos de cada rol. |

### Regles que s'han aplicat (provisionals)

- **Catàleg** del document «CONTROL D'ESTOC punts global»: punts segons Diputació (poden tenir decimals, p. ex. 1,5)
  i dos màxims per producte: **habitatge petit** (1-4 persones) i **habitatge gran** (5-8). «-» al document = 0 (no en pot agafar).
- Per decidir si un habitatge és petit o gran es compten les persones de **4 anys o més** (adults, sèniors i nens; els infants no), com diu l'especificació.
  El llindar (4) i si compten els infants es canvien a *Tauler › Tenda i límits*.
- Els màxims compten **per període** (si una família ve dues vegades el mateix mes, el que s'ha endut la primera vegada compta).
- **Punts al mes** segons les persones de 4 anys o més (els infants no compten): 1 → 125, 2 → 135, 3 → 155, 4 → 170,
  5 → 215, 6 → 225, 7 → 255, 8 o més → 275. Es canvien a *Serveis Socials › Trams de punts* o a mà a cada habitatge.

## Codis

- Cada **categoria** té un codi (LE, CL, AS…). En escriure'l a la tauleta, s'obre la llista d'aquella categoria.
- Cada **producte i mida** té el seu codi (LE01.6, LE01.1…). En escriure'l s'afegeix 1 unitat a la cistella.
- Cada **habitatge** té el seu número d'expedient (001, 002…). Les famílies no porten cap targeta:
  l'expedient s'obre escrivint el número o cercant el nom.
- Les **etiquetes de producte** s'imprimeixen des de la pantalla d'inici: són horitzontals, com les de la
  prestatgeria d'un supermercat, 3 per fila i 24 per full A4, amb el nom, la mida, els punts i el codi. No porten cap codi QR.

Si un producte té el seu **codi de barres** (EAN) registrat, també es pot llegir el del mateix envàs amb una
pistola lectora: funciona com un teclat.

## Provar-ho en un ordinador

Cal Python 3.11 o més nou.

```bash
python -m venv .venv
.venv\Scripts\activate        # a Linux: source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py dades_demo   # NOMÉS per provar: crea famílies d'exemple, estoc i usuaris
python manage.py buidar_dades --confirmo   # esborra famílies, lliuraments i estoc (deixa el catàleg a 0)
python manage.py runserver 0.0.0.0:8000
```

Obriu http://localhost:8000. Usuaris de prova (contrasenya `rebost2026`):

| Usuari | Rol |
|---|---|
| `admin` | Tot |
| `serveis` | Serveis Socials |
| `gestio` | Voluntariat amb estoc, informes i configuració |
| `voluntari` | Voluntariat |

Proves automàtiques: `python manage.py test rebost`

## Instal·lació al servidor del local

### Material recomanat

- **Servidor**: un mini PC amb Windows 10/11 (tipus Intel N100, amb disc SSD): és robust, té rellotge amb pila (important sense internet) i no fa servir targeta SD.
- **Router WiFi** independent (no cal que tingui internet). El servidor s'hi connecta per cable i se li reserva sempre la mateixa **IP** (p. ex. 192.168.8.10).
- **SAI** (bateria) petit perquè un tall de llum no faci malbé les dades.
- 4 tauletes i, si es vol, pistoles lectores de codis de barres Bluetooth.
- 2 llapis USB per a les còpies de seguretat.

### Instal·lar

1. Descarregueu `EspaiRebost-Setup-x.y.z.exe` de la pàgina de versions:
   <https://github.com/markconway09/EspaiRebost/releases/latest>
2. Feu-hi doble clic al servidor. No demana permisos d'administrador. Deixeu marcat «Engegar l'Espai Rebost sol en encendre l'ordinador».
   (Windows pot avisar que és d'un «editor desconegut»: *Més informació › Executa igualment*.)
3. S'obre el navegador amb la **primera configuració** (només des del mateix servidor):
   - **Començar de zero**: creeu l'usuari d'administració (el catàleg ja hi és carregat), o
   - **Portar les dades d'una instal·lació anterior**: escriviu la carpeta `dades` de la versió portable
     (atureu-la abans). Es copien la base de dades, la clau de xifratge i les còpies; l'original no es toca.
4. La primera vegada, si Windows pregunta pel tallafoc, permeteu-ho a les **xarxes privades** (perquè hi arribin les tauletes).
5. A les tauletes, obriu l'adreça que surt a la icona del costat del rellotge (*Adreces per a les tauletes*, p. ex. `http://192.168.8.10:8000`) i afegiu-la a la pantalla d'inici.
6. Creeu els usuaris de cada persona a *Tauler › Usuaris*.

El programa funciona sense finestra: té una **icona al costat del rellotge** (quadrat verd amb una R) amb *Obrir*, *Adreces per a les tauletes*,
*Carpeta de dades*, *Actualitzacions* i *Aturar*. Al menú Inici hi ha també *Còpia de seguretat*, *Canviar una contrasenya* i *Carpeta de dades*.

| On | Què |
|---|---|
| `%LOCALAPPDATA%\Programs\EspaiRebost` | El programa. Les actualitzacions el substitueixen sencer. |
| `%LOCALAPPDATA%\EspaiRebost` | **Les dades**: `rebost.sqlite3`, `clau_xifratge.key`, `clau_secreta.txt`, `copies\`, `registre.txt`. Ni les actualitzacions ni la desinstal·lació no les toquen. |

### Actualitzar

A *Tauler › Actualitzacions* (només administradors):

- **Amb internet**: el programa mira un cop al dia si hi ha versió nova i ho avisa al *Resum*. *Descarregar i instal·lar* ho fa tot sol.
- **Sense internet**: en un altre ordinador, descarregueu de la pàgina de versions els **dos** fitxers
  (`EspaiRebost-Setup-x.y.z.exe` i `EspaiRebost-Setup-x.y.z.exe.sig`), porteu-los amb un llapis USB i pugeu-los a la mateixa pàgina.
  També es pot fer doble clic a l'instal·lador al servidor.

Sempre: es comprova que l'instal·lador està **signat** per nosaltres (si no, no s'instal·la), es fa una **còpia de seguretat**, s'atura el programa
uns segons, s'actualitza i es torna a engegar. Les tauletes només s'han de tornar a carregar. Mai no s'actualitza sense que un administrador ho demani.

Per tornar enrere: instal·leu la versió anterior (l'instal·lador avisa que és més antiga), restaureu la còpia feta just abans d'actualitzar i
esborreu `versio.txt` de la carpeta de dades.

### Des del codi font (Linux, o per provar)

```bash
pip install -r requirements.txt
python manage.py createsuperuser
python servidor.py          # migra, recull els estils i serveix al port 8000 (REBOST_PORT per canviar-lo)
```

Les dades van a `dades/` (o a la carpeta de `REBOST_DADES`). La clau secreta es crea sola a `dades/clau_secreta.txt`
(o es dona amb `REBOST_CLAU_SECRETA`).

### Importar famílies d'un Excel

Del full «Directori Usuaris» (telèfon, «Cognom, Nom», menors 0-3, menors 4-12, adults, sèniors, punts, tècnic, observacions).
El nom suplent surt de la columna «Cognom, Nom 2» o, si no n'hi ha, del segon nom de «Cognom, Nom» (separat per «/» o «i»);
els sèniors van a la seva columna; si els punts són buits, s'hi posen els suggerits. Amb una versió nova de la llista,
les famílies que ja hi són (mateix nom o, si ha canviat, mateix telèfon) s'actualitzen (noms, telèfon i persones) i les
noves s'afegeixen; les que ja no hi surten només s'avisen.

```bash
python manage.py importar_families "Registre_Usuaris_Atenció.xlsx" --simulacio   # només mostra què faria
python manage.py importar_families "Registre_Usuaris_Atenció.xlsx"
python manage.py importar_families "Registre_Usuaris_Atenció.xlsx" --recalcular-punts   # i a més posa a tothom els punts dels trams
```

### Còpies de seguretat (molt important)

Des de *Tauler › Còpies de seguretat*, des del menú Inici (*Còpia de seguretat*) o amb una ordre:

```bash
EspaiRebost-ordres.exe copia                       # versió instal·lada (a la carpeta del programa)
EspaiRebost-ordres.exe copia_seguretat --desti E:/ # a un llapis USB
python manage.py copia_seguretat                   # des del codi font
```

Programeu-la cada nit (Programador de tasques de Windows o `cron` a Linux) i porteu
setmanalment una còpia fora del local. Per restaurar-la, atureu el programa i substituïu
`rebost.sqlite3` de la carpeta de dades pel fitxer de la còpia (cal tenir el mateix `clau_xifratge.key`).

### Protecció de dades

Hi ha dades personals de famílies en situació vulnerable (RGPD).

- **Xifratge**: els noms, telèfon, persones, especificitats (halal, celíac, lactosa), al·lèrgies i comentaris de cada
  habitatge es guarden **xifrats** a la base de dades (`rebost/xifratge.py`). El codi de l'expedient, els punts i les
  dates no van xifrats (calen per obrir l'expedient i calcular els períodes) i no identifiquen ningú sense el nom.
- **Clau**: `dades/clau_xifratge.key` (es crea sola; també es pot donar amb la variable `REBOST_CLAU_XIFRATGE`).
  Les còpies de seguretat **no** la porten. **Guardeu-ne una còpia en lloc segur**: sense la clau no es poden recuperar
  les famílies. A *Tauler › Xifratge* hi ha l'empremta per comprovar que una còpia de la clau és la bona, i un administrador en pot descarregar una còpia.
- **Esborrar una família**: a la seva fitxa, *Esborrar dades*. S'esborra l'expedient i el seu historial a
  l'administració; els lliuraments es conserven anònims perquè l'estoc i els informes quadrin.
- Altres recomanacions: contrasenya WiFi forta (WPA2/WPA3), un usuari per persona (mai compartits), i recollir
  només les dades imprescindibles.

## Estructura

- `rebost/models.py` – dades i regles (punts, estoc, màxims)
- `rebost/views.py` – pantalles
- `rebost/templates/rebost/` – plantilles HTML
- `rebost/static/rebost/` – estil i JavaScript de la tenda
- `rebost/cataleg_inicial.py` – llistat inicial de productes
- `rebost/xifratge.py` – xifratge de les dades de les famílies
- `rebost/vistes_serveis.py` – tauler de Serveis Socials i calendari de cites
- `rebost/cites.py` – franges, calendari i programació de cites
- `rebost/permisos.py` – catàleg de permisos i rols (plantilles)
- `rebost/vistes_tauler.py` – tauler d'administració (configuració, usuaris, còpies, activitat, manteniment)
- `rebost/vistes_configuracio.py` – esborrat complet d'una família
- `rebost/excel.py` – lectura i escriptura de fitxers Excel (.xlsx) sense dependències
- `rebost/arrencada.py` – en engegar: còpia si ha canviat la versió, migracions i catàleg inicial
- `rebost/primera.py` – primera configuració (crear l'administrador o importar dades anteriors)
- `rebost/actualitzacions.py` – comprovar, descarregar, verificar i instal·lar versions noves
- `escriptori/` – el programa de Windows: `inici.py` (servidor + icona), `construir.py` (PyInstaller + Inno Setup),
  `installador.iss`, `signatura.py` (signatura de les actualitzacions)
- `.github/workflows/` – proves a cada canvi i publicació de versions
- `rebost/management/commands/` – ordres: `carregar_dades_inicials`, `dades_demo`, `buidar_dades`, `copia_seguretat`, `importar_families`

## Publicar una versió nova

1. Canvieu el número a `rebost/__init__.py` (p. ex. `1.1.0`) i pugeu el canvi.
2. Creeu i pugeu l'etiqueta: `git tag v1.1.0` i `git push origin v1.1.0`.
3. GitHub (*Actions › Publicar versió*) passa les proves, construeix l'instal·lador, el signa i crea la versió
   a la pàgina de *Releases*. Hi podeu editar les notes: són les que es veuen a *Tauler › Actualitzacions*.

Per construir-lo a mà: `pip install -r requirements-construccio.txt`, instal·leu [Inno Setup 6](https://jrsoftware.org/isinfo.php)
i executeu `python escriptori/construir.py` (resultat a `dist/`).

### Claus de signatura

- **Clau de les actualitzacions** (Ed25519): la pública és a `rebost/actualitzacions.py`; la privada és el secret
  `REBOST_CLAU_SIGNATURA` del repositori (*Settings › Secrets and variables › Actions*) i n'heu de guardar una còpia fora del projecte.
  **No la pugeu mai al repositori.** Si es perd, cal fer-ne una de nova (`python escriptori/signatura.py genera <carpeta>`), posar la
  pública nova al codi i instal·lar a mà (doble clic) la primera versió signada amb la clau nova.
- **Certificat de Windows** (opcional): treu l'avís d'«editor desconegut». Si en teniu un, poseu el `.pfx` en base64 al secret
  `CERTIFICAT_PFX_BASE64` i la contrasenya a `CERTIFICAT_CONTRASENYA`; el flux de publicació el fa servir sol.
