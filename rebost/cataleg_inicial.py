"""
Catàleg inicial de categories i productes, tret del document
«Espai rebost Gelida Solidària - CONTROL D'ESTOC punts global».

- PUNTS: els «punts per unitat segons Diputació» del document (poden tenir decimals).
- MÀXIMS: unitats per habitatge i període, segons si l'habitatge és PETIT (1-4 persones)
  o GRAN (5-8 persones). Al document, «-» vol dir que aquell tram no en pot agafar (0).
- Els noms s'han passat a minúscules i s'hi han corregit algunes faltes del document
  (frutes, xoxolata, ropa, bayetes, pà, pastel, motllo, compresses, bebés).
- Al document la coca tenia el codi CD05 (repetit amb la xocolata per a nens):
  se li ha donat el CD09.

Tot es pot canviar des de la pantalla Estoc (fitxa de cada producte) o des de Configuració.

Format de cada producte: (codi, nom, unitat, punts, màxim habitatge petit, màxim habitatge gran)
None = sense límit · 0 = no en pot agafar
"""

CATEGORIES = [
    # codi, nom, exemples, color
    ("LE", "Líquids envasats", "llet, sucs, brous, oli, tomàquet fregit o triturat, etc.", "#1f6f8b"),
    ("CL", "Conserves de llegum", "cigrons, llenties, mongetes, pèsols, etc.", "#8a5a14"),
    ("LL", "Llauna", "tonyina, sardines", "#4b6584"),
    ("AS", "Aliments secs", "arròs, pasta, farina, Colacao, sal, llegum sec, etc.", "#9c6b30"),
    ("CD", "Capritxos i dolços", "xocolates, galetes, melmelades, crispetes, caramels, etc.", "#a23b72"),
    ("FV", "Fruita i verdura", "fruita i verdura fresca en bosses que fem nosaltres", "#2e7d32"),
    ("PR", "Proteïna", "bosses de pollastre, carn o peix, ous", "#b23a3a"),
    ("RC", "Refrigerats i congelats", "pizzes, pasta fresca, iogurts, gelats, etc.", "#2a5ea8"),
    ("ND", "Neteja domèstica", "detergent, rentavaixelles, fregaterres, baietes, lleixiu, etc.", "#5a4fa2"),
    ("HP", "Higiene personal", "sabó de dutxa, xampú, compreses, bolquers, etc.", "#00796b"),
    ("AB", "Alimentació bebès", "potets de verdura i fruita, papilles, etc.", "#c2185b"),
    ("SC", "Sense categoria", "productes sense punts", "#616161"),
]

PRODUCTES = {
    "LE": [
        ("LE01", "Llet de vaca sencera", "1 litre", "1", 24, 48),
        ("LE01.6", "Llet de vaca sencera", "6 litres", "4", 4, 8),
        ("LE02", "Llet de vaca semi", "1 litre", "1", 24, 48),
        ("LE02.6", "Llet de vaca semi", "6 litres", "4", 4, 8),
        ("LE03", "Llet de vaca sense lactosa", "1 litre", "1", 24, 48),
        ("LE03.6", "Llet de vaca sense lactosa", "6 litres", "4", 4, 8),
        ("LE04", "Llet de barista", "1 litre", "1", 24, 48),
        ("LE04.6", "Llet de barista", "6 litres", "4", 4, 8),
        ("LE05", "Suc de fruites", "1 litre", "2", 4, 6),
        ("LE05.P", "Suc de fruites", "Fins a 500 ml", "1", 4, 6),
        ("LE06", "Refresc", "Fins a 500 ml", "2", 4, 8),
        ("LE06.G", "Refresc", "Més de 500 ml", "4", 1, 2),
        ("LE07", "Aigua", "Fins a 500 ml", "1", 6, 12),
        ("LE07.G", "Aigua", "Més de 500 ml", "2", 2, 4),
        ("LE08.C", "Brou fet de carn", "1 litre", "2", 2, 3),
        ("LE08.P", "Brou fet de peix", "1 litre", "2", 2, 3),
        ("LE09", "Oli de gira-sol", "1 litre", "8", 1, 2),
        ("LE10", "Oli d'oliva", "1 litre", "10", 1, 2),
        ("LE11", "Tomàquet fregit", "Unitat", "1", 4, 8),
        ("LE11.3", "Tomàquet fregit", "Pack de 3", "2", 3, 5),
        ("LE12", "Tomàquet triturat", "Llauna", "1", 2, 4),
    ],
    "CL": [
        ("CL01", "Cigrons", "Pot de vidre", "2", 3, 4),
        ("CL01.P", "Cigrons", "Pot de vidre petit", "1", 6, 8),
        ("CL02", "Llenties", "Pot de vidre", "2", 3, 4),
        ("CL02.P", "Llenties", "Pot de vidre petit", "1", 6, 8),
        ("CL03", "Mongeta blanca", "Pot de vidre", "2", 3, 4),
        ("CL03.P", "Mongeta blanca", "Pot de vidre petit", "1", 6, 8),
        ("CL04", "Mongeta vermella", "Pot de vidre", "2", 3, 4),
        ("CL04.P", "Mongeta vermella", "Pot de vidre petit", "1", 6, 8),
        ("CL05", "Llegum preparat", "Llauna", "2", 2, 4),
        ("CL05.G", "Llegum preparat", "Llauna molt gran", "8", 0, 1),
        ("CL06", "Pèsols", "Llauna", "2", 2, 4),
        ("CL07", "Verdures per a ensaladilla russa", "Pot de vidre", "2", 3, 6),
    ],
    "LL": [
        ("LL01", "Tonyina", "Pack de 3 de 70 g", "3", 3, 5),
        ("LL01.G", "Tonyina en bossa", "Pack familiar", "8", 0, 1),
        ("LL02", "Sardines", "Llauna individual", "3", 3, 5),
    ],
    "AS": [
        ("AS01", "Arròs", "1 kg", "3", 2, 3),
        ("AS02", "Pasta", "0,5 kg espaguetis", "1.5", 4, 8),
        ("AS03", "Pasta", "0,5 kg macarrons", "1.5", 4, 8),
        ("AS04", "Pasta", "0,5 kg altres formes", "1.5", 4, 8),
        ("AS05", "Llenties", "1 kg", "3", 2, 3),
        ("AS05.P", "Llenties", "0,5 kg", "1.5", 4, 8),
        ("AS06", "Cigrons", "1 kg", "3", 2, 3),
        ("AS06.P", "Cigrons", "0,5 kg", "1.5", 4, 8),
        ("AS07", "Mongeta blanca", "1 kg", "3", 2, 3),
        ("AS07.P", "Mongeta blanca", "0,5 kg", "1.5", 4, 8),
        ("AS08", "Sucre", "1 kg", "2", 1, 1),
        ("AS09", "Farina", "1 kg", "2", 1, 2),
        ("AS10", "Sal", "1 paquet", "2", 1, 1),
        ("AS11", "Pastilles de brou", "1 paquet", "2", 2, 3),
        ("AS12", "Cereals d'esmorzar", "1 paquet o bossa", "3", 1, 2),
        ("AS13", "Colacao", "1 envàs", "3", 1, 1),
        ("AS14", "Puré de patata", "1 caixa", "2", 1, 2),
    ],
    "CD": [
        ("CD01.G", "Galetes seques", "Pack de 4", "2", 1, 2),
        ("CD01.P", "Galetes seques", "Paquet individual", "1", 2, 4),
        ("CD02", "Galetes de xocolata", "Paquet individual", "3", 1, 2),
        ("CD03", "Crispetes", "Bossa individual", "2", 1, 2),
        ("CD04", "Xocolata en tauleta", "1 tauleta", "3", 1, 2),
        ("CD05", "Xocolata per a nens", "1 individual", "3", 2, 4),
        ("CD06", "Melmelada", "1 pot", "2", 1, 2),
        ("CD07", "Caramels", "1 paquet", "3", 1, 2),
        ("CD08", "Xupa-xups i similars", "Individual", "1", 4, 8),
        ("CD09", "Coca o pa de pessic", "1 paquet", "3", 1, 2),
    ],
    "FV": [
        ("FV01.3", "Patates", "Bossa de 3 kg", "3", 1, 2),
        ("FV01.6", "Patates", "Bossa de 6 kg", "6", 0, 1),
        ("FV02.P", "Bossa preparada de fruita i verdura", "Per a 1-4 persones", "0", 1, 0),
        ("FV02.G", "Bossa preparada de fruita i verdura", "Per a 5 o més persones", "0", 0, 1),
    ],
    "PR": [
        ("PR01.P", "Bossa preparada de pollastre", "Per a 1-4 persones", "5", 1, 0),
        ("PR01.G", "Bossa preparada de pollastre", "Per a 5 o més persones", "5", 0, 1),
        ("PR02.P", "Bossa preparada de carn", "Per a 1-4 persones", "5", 1, 0),
        ("PR02.G", "Bossa preparada de carn", "Per a 5 o més persones", "5", 0, 1),
        ("PR03.P", "Bossa preparada de peix", "Per a 1-4 persones", "5", 1, 0),
        ("PR03.G", "Bossa preparada de peix", "Per a 5 o més persones", "5", 0, 1),
        ("PR04", "Ous", "1 dotzena", "4", 1, 2),
    ],
    "RC": [
        ("RC01", "Pizza", "1 familiar", "5", 0, 1),
        ("RC02", "Base de pizza", "1 individual", "2", 2, 4),
        ("RC03", "Pasta fresca", "Per a 2 persones", "0", 2, 4),
        ("RC04", "Gyozas o similars", "Per a 2 persones", "0", 2, 4),
        ("RC05.P", "Iogurt i similars", "Pot individual", "0", 4, 8),
        ("RC05.G", "Iogurt i similars", "Pot familiar", "0", 1, 2),
        ("RC06", "Pastís especial familiar", "1 pastís", "0", 0, 1),
        ("RC07", "Gelat", "Individual", "0", 4, 8),
    ],
    "ND": [
        ("ND01.G", "Detergent de roba", "Ampolla molt gran", "6", 0, 1),
        ("ND01", "Detergent de roba", "Ampolla normal", "4", 1, 2),
        ("ND02", "Fregaterres", "Ampolla normal", "4", 1, 1),
        ("ND03", "Netejador de superfícies", "Ampolla normal", "3", 1, 1),
        ("ND04.G", "Rentavaixelles", "Ampolla molt gran", "4", 0, 1),
        ("ND04", "Rentavaixelles", "Ampolla normal", "2", 1, 2),
        ("ND05", "Rentavaixelles de màquina", "Pastilles", "2", 1, 2),
        ("ND06", "Lleixiu", "Ampolla normal", "3", 1, 1),
        ("ND07", "Baietes de mobles", "1 paquet", "3", 1, 1),
        ("ND08", "Baietes de terra", "1 paquet", "3", 1, 1),
        ("ND09", "Suavitzant", "Ampolla", "3", 1, 1),
    ],
    "HP": [
        ("HP01.G", "Sabó de dutxa", "Ampolla gran", "5", 0, 1),
        ("HP01", "Sabó de dutxa", "Ampolla petita", "3", 1, 2),
        ("HP02.G", "Xampú", "Ampolla gran", "5", 0, 1),
        ("HP02", "Xampú", "Ampolla petita", "3", 1, 2),
        ("HP03", "Compreses", "Caixa", "0", 1, 2),
        ("HP04.1", "Bolquers nounats", "Paquet", "0", 1, 1),
        ("HP04.2", "Bolquers petits", "Paquet", "0", 1, 1),
        ("HP04.3", "Bolquers mitjans", "Paquet", "0", 1, 1),
        ("HP04.4", "Bolquers grans", "Paquet", "0", 1, 1),
    ],
    "AB": [
        ("AB01", "Potets de verdures", "Pot petit", "2", 6, 8),
        ("AB02", "Potets de fruites", "Pot petit", "2", 6, 8),
        ("AB03", "Papilles", "Caixa individual", "2", 6, 8),
    ],
    "SC": [
        ("SC01", "Pa de motlle", "1 paquet", "0", 1, 2),
        ("SC02", "Tint de cabells", "Paquet", "0", 1, 1),
        ("SC03", "Colònia de dona", "Ampolla", "0", 1, 1),
        ("SC04", "Colònia d'home", "Ampolla", "0", 1, 1),
        ("SC05", "Laca d'ungles", "Potets", "0", 3, 3),
        ("SC06", "Sacarina", "Capsa", "0", 1, 2),
    ],
}

# Informació dietètica orientativa (es pot revisar a la fitxa de cada producte)
CONTE_GLUTEN = {"AS02", "AS03", "AS04", "AS09", "AS11", "AS12", "CD01.G", "CD01.P", "CD02", "CD09",
                "RC01", "RC02", "RC03", "RC04", "RC06", "AB03", "SC01"}
CONTE_LACTOSA = {"LE01", "LE01.6", "LE02", "LE02.6", "LE04", "LE04.6", "AS13", "CD02", "CD04", "CD05",
                 "RC01", "RC05.P", "RC05.G", "RC06", "RC07"}

# Productes que NO són halal (o que no se'n pot assegurar): carn i pollastre sense certificar,
# brous i pastilles de brou de carn, llegum preparat (sol portar embotit), plats preparats
# (pizza, gyozas, pasta farcida) i llaminadures, pastissos i gelats que solen portar gelatina.
# Tots els altres (també la neteja i la higiene) es marquen com a halal.
NO_HALAL = {"LE08.C", "AS11", "CL05", "CL05.G", "PR01.G", "PR01.P", "PR02.G", "PR02.P",
            "RC01", "RC03", "RC04", "RC06", "RC07", "CD07", "CD08"}

# Punts per període segons el nombre de persones (es canvien a Configuració › Trams de punts)
# Punts al mes segons les persones de 4 anys o més (els infants no compten). Amb més de 8, els de l'últim.
TRAMS_PUNTS = [(1, 1, 125), (2, 2, 135), (3, 3, 155), (4, 4, 170), (5, 5, 215), (6, 6, 225), (7, 7, 255),
               (8, 99, 275)]
