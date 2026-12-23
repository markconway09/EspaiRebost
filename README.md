# Espai Rebost · Gelida Solidària

Programa per gestionar l'estoc i les famílies ateses a l'Espai Rebost.

S'instal·la en un ordinador del local i funciona **sense internet**. Les tauletes s'hi connecten pel WiFi
i el fan servir des del navegador: no cal instal·lar-hi res.

## Què fa

| Qui | Què hi fa |
|---|---|
| **Voluntariat de tenda** | Obre l'expedient de la família, l'acompanya amb la tauleta i marca els productes que s'endú. |
| **Serveis Socials** | Porta els expedients de les famílies (persones, dietes, al·lèrgies, punts, revisions) i en programa les cites. |
| **Gestió de l'Espai** | Porta el catàleg i l'estoc, consulta els informes i configura el programa. |

En marcar cada producte, el programa:

- **descompta els punts** de la família,
- **descompta l'estoc** en acabar el lliurament. Si el programa diu que no en queda però n'hi ha al prestatge, es pot
  afegir igualment: l'estoc queda en negatiu i el producte es marca per recomptar,
- **avisa** si se supera el màxim d'unitats per família, o si el producte no és apte (halal, gluten, lactosa, al·lèrgies).

A *Tauler › Tenda i límits* es pot triar que l'estoc i el màxim per família **es facin complir**: llavors no es poden
posar a la cistella més unitats de les que toquen.

Cada persona només veu el que li permet el seu rol.

## Pantalles

- **Inici**: el que cadascú necessita a mà segons el seu rol: cercar una família pel codi o el nom, veure'n el resum i anar a la cistella,
  les famílies citades avui, les cistelles en curs, les revisions pendents, l'estoc que s'acaba o cal recomptar, avisos
  i dreceres.
- **Calendari**: les famílies citades cada dia, amb «Atendre» i «No s'ha presentat».
- **Serveis Socials**: expedients, calendari de cites, la llista de famílies amb les seves cites (a dalt, les que cal
  revisar), targetes impreses amb les properes cites de cada família, horaris d'atenció i exportar la llista a Excel.
- **Lliuraments**: tots els lliuraments, amb els productes i els punts de cadascun.
- **Estoc**: el nivell de cada producte, entrades i recomptes ràpids, i l'historial de cada producte.
- **Informes**: què surt més, què s'esgota, què no surt i què cal comprar. Es poden descarregar per a l'Ajuntament.
- **Etiquetes**: etiquetes de prestatgeria (24 per full A4) amb el nom, els punts i el codi de cada producte, i una franja
  amb el color de la seva categoria. Es pot triar la mida de cada text.
- **Tauler d'administració**: configuració, usuaris i permisos, còpies de seguretat, registre d'activitat i actualitzacions.
- **Importar i exportar**: totes les dades en un sol fitxer xifrat amb contrasenya (.rebost) amb les famílies, catàleg i estoc, trams, configuració,
  usuaris, cites, lliuraments, moviments i activitat; també es pot treure en Excel sense xifrar. Serveix per fer-ne una còpia, passar-les a un altre ordinador o
  carregar-les en una instal·lació nova. Abans d'importar es mostra què canviarà. També s'hi pot importar el registre
  de Serveis Socials.

Una instal·lació nova comença buida: no porta cap família ni cap producte.

Cada persona pot triar el mode **clar**, **fosc** o **automàtic**.

## Com funcionen els punts i els límits

- Cada família té uns **punts al mes** segons les persones de 4 anys o més: 1 → 125, 2 → 135, 3 → 155, 4 → 170,
  5 → 215, 6 → 225, 7 → 255, 8 o més → 275.
- Cada producte val uns punts i té un **màxim per família**, diferent per a famílies petites (1-4 persones) i grans (5 o més).
- Els màxims compten per període: el que una família s'ha endut abans dins del mateix mes també compta.
- Tot això es pot canviar al Tauler d'administració i a *Serveis Socials › Trams de punts*.

## Codis

- Cada **categoria** té un codi (LE, CL…): en escriure'l a la tauleta, s'obre aquella categoria.
- Cada **producte** té un codi (LE01.6…): en escriure'l, s'afegeix una unitat a la cistella.
  El codi es posa sol: un número nou de la categoria o, si és una versió d'un producte que ja hi és, el mateix número
  amb un punt i el que s'hi escrigui (LE01 → LE01.6). Si cal, també es pot escriure a mà.
  També es pot llegir el codi de barres de l'envàs amb una pistola lectora.
- Cada **família** té un número d'expedient (001, 002…). Se'ls pot donar una targeta impresa amb les properes cites.
- La **revisió de l'expedient** no es posa a mà: cal revisar una família quan ja no té cap cita programada.

## Material recomanat

- Un **mini PC** amb Windows 10/11 com a servidor, connectat per cable al router.
- Un **router WiFi** propi (no cal que tingui internet).
- Un **SAI** (bateria) petit, perquè un tall de llum no faci malbé les dades.
- Les **tauletes** i, si es vol, pistoles lectores de codis de barres.
- Dos **llapis USB** per a les còpies de seguretat.

## Instal·lar

1. Descarregueu `EspaiRebost-Setup-x.y.z.exe` de la [pàgina de versions](https://github.com/markconway09/EspaiRebost/releases/latest)
   i obriu-lo a l'ordinador servidor. Si Windows avisa d'un «editor desconegut»: *Més informació › Executa igualment*.
2. S'obre el navegador. Trieu **començar de zero** (creeu l'usuari d'administració) o **portar les dades** de la
   versió anterior del programa.
3. Si Windows pregunta pel tallafoc, permeteu-ho a les xarxes privades.
4. A les tauletes, obriu l'adreça que surt a la icona del costat del rellotge (*Adreces per a les tauletes*)
   i afegiu-la a la pantalla d'inici.
5. Creeu un usuari per a cada persona a *Tauler › Usuaris*.

El programa s'engega sol en encendre l'ordinador i no obre cap finestra: només hi ha una **icona verda amb una R**
al costat del rellotge, des d'on es pot obrir o aturar, i triar si s'engega sol o no (*Engegar amb Windows*).

## Actualitzar

A *Tauler › Actualitzacions*:

- **Amb internet**: el programa avisa quan hi ha una versió nova. «Descarregar i instal·lar» ho fa tot sol.
- **Sense internet**: en un altre ordinador, descarregueu els **dos** fitxers de la versió
  (`.exe` i `.exe.sig`), porteu-los amb un llapis USB i pugeu-los a la mateixa pàgina.

Abans d'actualitzar es fa sempre una còpia de seguretat, i el programa comprova que la versió és oficial.
Les dades no es toquen. Les tauletes només s'han de tornar a carregar.

## Còpies de seguretat

Feu-ne sovint a *Tauler › Còpies de seguretat* (o des del menú Inici, *Còpia de seguretat*) i porteu-ne una
cada setmana fora del local en un llapis USB.

## Protecció de dades

El programa guarda dades personals de famílies en situació vulnerable.

- Els noms, telèfons, persones, dietes, al·lèrgies i comentaris es guarden **xifrats**.
- Per llegir-los cal la **clau de xifratge**. Les còpies de seguretat no la porten: **guardeu-ne una còpia en un lloc
  segur** (*Tauler › Xifratge › Descarregar la clau*). Sense la clau, les dades de les famílies no es poden recuperar.
- Es pot esborrar una família des de la seva fitxa. Els seus lliuraments es conserven sense nom, perquè l'estoc quadri.
- Feu servir una contrasenya WiFi forta i un usuari per a cada persona, mai compartit.

---

Informació tècnica (provar-lo, el codi, publicar versions): [DESENVOLUPAMENT.md](DESENVOLUPAMENT.md).
