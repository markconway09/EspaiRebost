"""
Models de dades de l'Espai Rebost.

- Serveis Socials gestionen els HABITATGES (famílies) i els seus punts.
- Gelida Solidària gestiona les CATEGORIES, els PRODUCTES i l'ESTOC.
- A la tenda es fan els LLIURAMENTS (les "compres" de cada habitatge), que
  descompten punts i estoc i respecten el màxim d'unitats per persona.
"""

import calendar
import datetime
import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import F, Sum
from django.utils import timezone

from .xifratge import CampXifrat


def suma_mesos(data, mesos):
    """Suma `mesos` a una data, ajustant el dia si el mes és més curt."""
    mes = data.month - 1 + mesos
    any_ = data.year + mes // 12
    mes = mes % 12 + 1
    dia = min(data.day, calendar.monthrange(any_, mes)[1])
    return datetime.date(any_, mes, dia)


# ---------------------------------------------------------------------------
# Configuració general del programa (una sola fila)
# ---------------------------------------------------------------------------

ORIGENS_PER_DEFECTE = "Donació\nCompra\nBanc dels Aliments\nRecapte\nAltres"


class Configuracio(models.Model):
    """Opcions que es poden canviar des de la pantalla Configuració, sense tocar el codi."""

    # Identitat
    nom_programa = models.CharField("nom del programa", max_length=60, default="Espai Rebost")
    nom_entitat = models.CharField("nom de l'entitat", max_length=100, default="Gelida Solidària")
    color_principal = models.CharField("color principal", max_length=7, default="#2f6b45",
                                       help_text="Color de la barra superior i dels botons.")
    mode_fosc = models.BooleanField(
        "mode fosc per defecte", default=False,
        help_text="Per a qui no n'hagi triat cap. Cada persona ho pot canviar per a ella mateixa "
                  "des del seu menú (Aparença: clar, fosc o automàtic).")

    # Límits de la cistella: si no es fan complir, només s'avisa
    limitar_estoc = models.BooleanField(
        "fer complir l'estoc", default=False,
        help_text="Si es marca, no es poden posar a la cistella més unitats de les que hi ha en estoc. Si no, "
                  "només s'avisa: l'estoc queda en negatiu i el producte es marca per recomptar.")
    limitar_maxim = models.BooleanField(
        "fer complir el màxim per família", default=False,
        help_text="Si es marca, cap família es pot endur més unitats d'un producte que el seu màxim per període. "
                  "Si no, només s'avisa.")

    # Regles dels lliuraments
    llindar_tram = models.PositiveSmallIntegerField(
        "habitatge petit: fins a … persones", default=4,
        help_text="Els habitatges fins a aquest nombre de persones fan servir el «màxim habitatge petit» "
                  "de cada producte; els més grans, el «màxim habitatge gran».")
    infants_compten = models.BooleanField(
        "els infants (0-3) compten per al tram", default=False,
        help_text="Si no es marca, per decidir si un habitatge és petit o gran només es compten les persones de 4 anys o més.")
    amagar_no_disponibles = models.BooleanField(
        "amagar a la tenda els productes que no corresponen a l'habitatge", default=True,
        help_text="Per exemple, la bossa per a habitatges grans no surt a un habitatge petit.")
    bloquejar_no_aptes = models.BooleanField(
        "impedir afegir productes no aptes", default=False,
        help_text="Si es marca, no es pot afegir un producte amb un avís dietètic (halal, gluten, lactosa, "
                  "al·lèrgens). Si no, només es demana confirmació.")
    mostrar_habituals = models.BooleanField("mostrar els productes habituals a la tenda", default=True)
    avis_poc_estoc = models.PositiveSmallIntegerField(
        "avisar a la tenda quan en quedin … o menys", default=5)
    periodicitat_defecte = models.PositiveSmallIntegerField(
        "periodicitat per defecte de les famílies noves", default=1,
        choices=[(1, "Mensual"), (2, "Bimestral"), (3, "Trimestral"), (6, "Semestral")])

    # Avisos i informes
    dies_esgota_rapid = models.PositiveSmallIntegerField(
        "«s'esgota ràpid» si l'estoc dura menys de … dies", default=14)
    dies_cobertura_compra = models.PositiveSmallIntegerField(
        "la compra suggerida cobreix … dies", default=30)

    # Horaris d'atenció (per programar les cites de les famílies)
    dies_atencio = models.CharField(
        "dies d'atenció", max_length=20, default="2,4",
        help_text="Dies de la setmana que la tenda atén famílies (1 = dilluns … 7 = diumenge).")
    hora_obertura = models.TimeField("hora d'obertura", default=datetime.time(10, 0))
    hora_tancament = models.TimeField("hora de tancament", default=datetime.time(13, 0),
                                      help_text="La darrera cita comença abans d'aquesta hora.")
    minuts_cita = models.PositiveSmallIntegerField(
        "hores cada … minuts", default=30,
        help_text="Les hores que es proposen en posar una cita (p. ex. cada 30 minuts: 16:00, 16:30…). "
                  "A cada hora s'hi poden posar tantes famílies com calgui.")

    # Estoc
    origens = models.TextField(
        "orígens de les entrades d'estoc", default=ORIGENS_PER_DEFECTE,
        help_text="Un per línia. Surten com a opcions en fer una entrada d'estoc.")

    class Meta:
        verbose_name = "configuració"
        verbose_name_plural = "configuració"
        permissions = [
            ("administrar", "Pot fer servir el tauler d'administració: usuaris, còpies, activitat i manteniment"),
            ("imprimir_etiquetes", "Pot imprimir etiquetes de producte"),
            ("exportar_dades", "Pot exportar les dades de les famílies (CSV)"),
            ("gestionar_horaris", "Pot canviar els horaris d'atenció"),
        ]

    def __str__(self):
        return "Configuració"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def actual(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def llista_origens(self):
        return [o.strip() for o in self.origens.splitlines() if o.strip()]

    def llista_dies_atencio(self):
        """[2, 4] = dimarts i dijous (1 = dilluns, com isoweekday())."""
        return sorted({int(d) for d in re.findall(r"[1-7]", self.dies_atencio or "")})


# ---------------------------------------------------------------------------
# Preferències de cada persona (aparença)
# ---------------------------------------------------------------------------

class Preferencies(models.Model):
    """El que cada persona tria per a ella mateixa, sigui quin sigui el seu rol."""

    CLAR = "clar"
    FOSC = "fosc"
    AUTOMATIC = "automatic"
    TEMES = [(CLAR, "Clar"), (FOSC, "Fosc"), (AUTOMATIC, "Automàtic (com el dispositiu)")]

    usuari = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                  related_name="preferencies", verbose_name="usuari")
    tema = models.CharField("aparença", max_length=10, choices=TEMES, blank=True,
                            help_text="Buit: el que hi hagi per defecte a Tauler › General.")

    class Meta:
        verbose_name = "preferències"
        verbose_name_plural = "preferències"

    def __str__(self):
        return f"Preferències de {self.usuari}"

    @classmethod
    def tema_de(cls, usuari):
        """El tema triat per la persona ('' si no n'ha triat cap)."""
        if not getattr(usuari, "is_authenticated", False):
            return ""
        return cls.objects.filter(usuari=usuari).values_list("tema", flat=True).first() or ""


# ---------------------------------------------------------------------------
# Registre d'activitat (qui ha fet què i quan)
# ---------------------------------------------------------------------------

class Activitat(models.Model):
    """Una línia del registre d'activitat del tauler.

    Mai no s'hi guarden noms ni dades personals de les famílies: només el codi de l'expedient.
    """

    ENTRADA = "entrada"
    LLIURAMENT = "lliurament"
    FAMILIA = "familia"
    ESTOC = "estoc"
    CATALEG = "cataleg"
    CONFIGURACIO = "configuracio"
    USUARI = "usuari"
    SISTEMA = "sistema"
    CITES = "cites"
    TIPUS = [
        (ENTRADA, "Sessió"), (LLIURAMENT, "Lliurament"), (FAMILIA, "Famílies"), (CITES, "Cites"), (ESTOC, "Estoc"),
        (CATALEG, "Catàleg"), (CONFIGURACIO, "Configuració"), (USUARI, "Usuaris"), (SISTEMA, "Sistema"),
    ]
    DIES_CONSERVAR = 730

    data = models.DateTimeField("data", default=timezone.now, db_index=True)
    usuari = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="+", verbose_name="usuari")
    nom_usuari = models.CharField("usuari", max_length=150, blank=True)
    tipus = models.CharField("tipus", max_length=20, choices=TIPUS)
    descripcio = models.CharField("descripció", max_length=300)
    enllac = models.CharField("enllaç", max_length=200, blank=True)

    class Meta:
        verbose_name = "activitat"
        verbose_name_plural = "registre d'activitat"
        ordering = ["-data", "-id"]

    def __str__(self):
        return f"{self.data:%d/%m/%Y %H:%M} {self.nom_usuari}: {self.descripcio}"

    @classmethod
    def registra(cls, usuari, tipus, descripcio, enllac=""):
        if usuari is not None and not getattr(usuari, "is_authenticated", False):
            usuari = None
        return cls.objects.create(
            usuari=usuari, nom_usuari=(usuari.get_username() if usuari else ""),
            tipus=tipus, descripcio=descripcio[:300], enllac=enllac[:200])

    @classmethod
    def neteja(cls):
        """Esborra les línies de més de dos anys."""
        limit = timezone.now() - datetime.timedelta(days=cls.DIES_CONSERVAR)
        return cls.objects.filter(data__lt=limit).delete()[0]


# ---------------------------------------------------------------------------
# Configuració de punts
# ---------------------------------------------------------------------------

class TramPunts(models.Model):
    """Punts suggerits per període segons les persones de 4 anys o més de l'habitatge."""

    persones_min = models.PositiveSmallIntegerField("persones (mínim)")
    persones_max = models.PositiveSmallIntegerField("persones (màxim)")
    punts = models.PositiveIntegerField("punts per període")

    class Meta:
        verbose_name = "tram de punts"
        verbose_name_plural = "trams de punts"
        ordering = ["persones_min"]

    def __str__(self):
        return f"{self.persones_min}–{self.persones_max} persones: {self.punts} punts"

    @classmethod
    def punts_per(cls, persones):
        tram = cls.objects.filter(persones_min__lte=persones, persones_max__gte=persones).first()
        if tram:
            return tram.punts
        # Si l'habitatge és més gran que l'últim tram, s'agafa l'últim; si és més petit que el primer, el primer.
        primer = cls.objects.order_by("persones_min").first()
        if primer and persones < primer.persones_min:
            return primer.punts
        ultim = cls.objects.order_by("-persones_max").first()
        return ultim.punts if ultim else 0


# ---------------------------------------------------------------------------
# Habitatges (Serveis Socials)
# ---------------------------------------------------------------------------

class Habitatge(models.Model):
    PERIODICITATS = [
        (1, "Mensual"),
        (2, "Bimestral"),
        (3, "Trimestral"),
        (6, "Semestral"),
    ]

    codi = models.CharField("codi", max_length=20, unique=True,
                            help_text="Número d'expedient.")
    # Totes les dades que identifiquen o descriuen la família es guarden XIFRADES.
    nom_principal = CampXifrat("nom principal", longitud=150)
    nom_suplent = CampXifrat("nom suplent", longitud=150, blank=True, default="")
    telefon = CampXifrat("telèfon", longitud=30, blank=True, default="")

    adults = CampXifrat("adults (13-65)", tipus="enter", default=1)
    seniors = CampXifrat("sèniors (més de 65)", tipus="enter", default=0)
    nens = CampXifrat("nens (4-12)", tipus="enter", default=0)
    infants = CampXifrat("infants (0-3)", tipus="enter", default=0)

    halal = CampXifrat("halal", tipus="booleà", default=False)
    celiac = CampXifrat("intolerància celíaca", tipus="booleà", default=False)
    lactosa = CampXifrat("intolerància a la lactosa", tipus="booleà", default=False)
    alergies = CampXifrat("al·lèrgies", longitud=200, blank=True, default="",
                          help_text="Deixeu-ho en blanc si no n'hi ha. Ex.: cacauets")

    punts_periode = models.PositiveIntegerField(
        "punts per període", null=True, blank=True,
        help_text="Si es deixa en blanc, s'hi posen els punts suggerits segons el nombre de persones.")
    periodicitat_mesos = models.PositiveSmallIntegerField(
        "periodicitat dels punts", choices=PERIODICITATS, default=1)
    data_inici_periode = models.DateField(
        "inici del primer període", default=datetime.date.today,
        help_text="Els punts es renoven cada període a partir d'aquesta data.")

    actiu = models.BooleanField("actiu", default=True)
    comentaris = CampXifrat("comentaris", blank=True, default="", multilinia=True)

    creat = models.DateTimeField("creat", auto_now_add=True)
    modificat = models.DateTimeField("modificat", auto_now=True)

    class Meta:
        verbose_name = "habitatge"
        verbose_name_plural = "habitatges"
        ordering = ["codi"]

    def __str__(self):
        # Sense el nom: aquest text es guarda sense xifrar a l'historial de l'administració.
        return f"Habitatge {self.codi}"

    # --- Persones ---------------------------------------------------------

    @property
    def persones_total(self):
        return self.adults + self.seniors + self.nens + self.infants

    @property
    def persones_computables(self):
        """Persones de 4 anys o més (adults, sèniors i nens; no infants).

        Són les que compten per als punts del període i per al màxim d'unitats."""
        return self.adults + self.seniors + self.nens

    def persones_tram(self, config=None):
        """Persones que es compten per decidir si l'habitatge és petit o gran."""
        config = config or Configuracio.actual()
        return self.persones_total if config.infants_compten else self.persones_computables

    def es_gran(self, config=None):
        config = config or Configuracio.actual()
        return self.persones_tram(config) > config.llindar_tram

    def esborrar_completament(self):
        """Esborra l'habitatge i totes les seves dades personals.

        Els lliuraments ja fets es conserven ANÒNIMS (sense cap vincle amb la família)
        perquè l'historial d'estoc i els informes continuïn quadrant.
        """
        from django.contrib.admin.models import LogEntry
        from django.contrib.contenttypes.models import ContentType

        with transaction.atomic():
            for lliu in self.lliuraments.filter(estat=Lliurament.OBERT):
                lliu.anullar()
            ids_lliu = [str(pk) for pk in self.lliuraments.values_list("pk", flat=True)]
            LogEntry.objects.filter(content_type=ContentType.objects.get_for_model(Habitatge),
                                    object_id=str(self.pk)).delete()
            LogEntry.objects.filter(content_type=ContentType.objects.get_for_model(Lliurament),
                                    object_id__in=ids_lliu).delete()
            self.lliuraments.update(habitatge=None, nota="")
            self.delete()

    def save(self, *args, **kwargs):
        if self.punts_periode is None:
            self.punts_periode = TramPunts.punts_per(self.persones_computables)
        super().save(*args, **kwargs)

    # --- Període actual ---------------------------------------------------

    def periode_actual(self, avui=None):
        """Retorna (inici, final_exclusiu) del període de punts en què estem."""
        avui = avui or timezone.localdate()
        n = self.periodicitat_mesos or 1
        inici = self.data_inici_periode
        if avui < inici:
            return inici, suma_mesos(inici, n)
        # Quants períodes sencers han passat
        mesos = (avui.year - inici.year) * 12 + (avui.month - inici.month)
        k = mesos // n
        comenc = suma_mesos(inici, k * n)
        if comenc > avui:
            k -= 1
            comenc = suma_mesos(inici, k * n)
        return comenc, suma_mesos(inici, (k + 1) * n)

    def lliuraments_periode(self):
        inici, final = self.periode_actual()
        return self.lliuraments.filter(
            estat=Lliurament.FINALITZAT,
            data_finalitzacio__date__gte=inici,
            data_finalitzacio__date__lt=final,
        )

    def punts_gastats(self):
        total = LiniaLliurament.objects.filter(
            lliurament__in=self.lliuraments_periode()
        ).aggregate(t=Sum(F("quantitat") * F("punts_unitat")))["t"]
        return total or 0

    def punts_disponibles(self):
        return (self.punts_periode or 0) - self.punts_gastats()

    def unitats_agafades(self, producte):
        """Unitats d'un producte ja lliurades en el període actual."""
        total = LiniaLliurament.objects.filter(
            lliurament__in=self.lliuraments_periode(), producte=producte
        ).aggregate(t=Sum("quantitat"))["t"]
        return total or 0

    # --- Cites i revisió -------------------------------------------------
    # L'expedient s'ha de revisar quan la família no té cap cita d'avui endavant: les cites que té
    # programades marquen fins quan dura el seu període (encara que algun mes no en tingui).

    def cites_properes(self):
        """Cites d'avui endavant que no estan anul·lades (es poden carregar de cop amb `amb_cites`)."""
        if not hasattr(self, "_cites_properes"):
            self._cites_properes = list(self.cites.filter(data_hora__date__gte=timezone.localdate())
                                        .exclude(estat=Cita.ANULLADA).order_by("data_hora"))
        return self._cites_properes

    @classmethod
    def amb_cites(cls, habitatges):
        """Carrega les cites properes de tota una llista de famílies amb una sola consulta."""
        habitatges = list(habitatges)
        per_familia = {h.pk: [] for h in habitatges}
        for ct in (Cita.objects.filter(habitatge_id__in=per_familia, data_hora__date__gte=timezone.localdate())
                   .exclude(estat=Cita.ANULLADA).order_by("data_hora")):
            per_familia[ct.habitatge_id].append(ct)
        for h in habitatges:
            h._cites_properes = per_familia[h.pk]
        return habitatges

    @classmethod
    def per_revisar(cls):
        """Famílies actives que no tenen cap cita d'avui endavant (queryset)."""
        amb_cita = (Cita.objects.filter(data_hora__date__gte=timezone.localdate())
                    .exclude(estat=Cita.ANULLADA).values("habitatge_id"))
        return cls.objects.filter(actiu=True).exclude(pk__in=amb_cita)

    @property
    def fi_cites(self):
        """Dia de la darrera cita programada (fins quan té cites), o None."""
        cites = self.cites_properes()
        return timezone.localdate(cites[-1].data_hora) if cites else None

    @property
    def cal_revisio(self):
        """Família activa sense cap cita d'avui endavant."""
        return self.actiu and not self.cites_properes()

    def especificitats(self):
        llista = []
        if self.halal:
            llista.append("Halal")
        if self.celiac:
            llista.append("Celíac")
        if self.lactosa:
            llista.append("Sense lactosa")
        if self.alergies:
            llista.append(f"Al·lèrgia: {self.alergies}")
        return llista


# ---------------------------------------------------------------------------
# Productes i estoc (Gelida Solidària)
# ---------------------------------------------------------------------------

class Categoria(models.Model):
    codi = models.CharField("codi", max_length=10, unique=True,
                            help_text="Codi que hi ha a la prestatgeria. Ex.: LE")
    nom = models.CharField("nom", max_length=100)
    descripcio = models.CharField("exemples", max_length=250, blank=True)
    ordre = models.PositiveSmallIntegerField("ordre", default=0)
    color = models.CharField("color", max_length=7, default="#5b7f5b",
                             help_text="Color del botó a la tauleta (format #rrggbb).")

    class Meta:
        verbose_name = "categoria"
        verbose_name_plural = "categories"
        ordering = ["ordre", "codi"]

    def __str__(self):
        return f"{self.codi} · {self.nom}"

    def seguent_codi(self):
        """Proposa el següent codi lliure de la categoria: LE + número (LE12, AS14…).

        Mira els números que ja hi ha just després del codi de la categoria
        (LE01.6 → 1, ND04G → 4) i en suma un. Les variants de mida (.6, .1…)
        les afegeix qui crea el producte si cal.
        """
        patro = re.compile(rf"^{re.escape(self.codi)}(\d+)", re.IGNORECASE)
        numeros, amplada = [], 2
        for codi in Producte.objects.filter(codi__istartswith=self.codi).values_list("codi", flat=True):
            m = patro.match(codi)
            if m:
                numeros.append(int(m.group(1)))
                amplada = max(amplada, len(m.group(1))) if len(m.group(1)) <= 3 else amplada
        n = (max(numeros) if numeros else 0) + 1
        while True:
            codi = f"{self.codi}{n:0{amplada}d}"
            if not Producte.objects.filter(codi__iexact=codi).exists():
                return codi
            n += 1


class Producte(models.Model):
    codi = models.CharField("codi", max_length=20, unique=True,
                            help_text="Codi individual per a cada producte i mida. Ex.: LE01.6")
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT,
                                  related_name="productes", verbose_name="categoria")
    nom = models.CharField("producte", max_length=120)
    unitat = models.CharField("la unitat", max_length=120,
                              help_text="Què és exactament una unitat. Ex.: Pack de 6 litres")
    codi_barres = models.CharField(
        "codi de barres", max_length=50, unique=True, blank=True, null=True,
        help_text="Si es deixa en blanc, s'utilitza el mateix codi del producte.")

    punts = models.DecimalField("punts per unitat", max_digits=7, decimal_places=2, default=0,
                                help_text="Es poden fer servir decimals (ex.: 1,5).")
    max_petit = models.PositiveSmallIntegerField(
        "màxim habitatge petit", null=True, blank=True,
        help_text="Unitats per període per a un habitatge petit (per defecte, 1-4 persones). "
                  "En blanc = sense límit · 0 = no en pot agafar.")
    max_gran = models.PositiveSmallIntegerField(
        "màxim habitatge gran", null=True, blank=True,
        help_text="Unitats per període per a un habitatge gran (per defecte, 5 o més persones). "
                  "En blanc = sense límit · 0 = no en pot agafar.")

    estoc = models.IntegerField("estoc actual", default=0, editable=False)
    estoc_minim = models.PositiveIntegerField(
        "estoc mínim", default=0, help_text="Per sota d'aquesta quantitat surt a la llista de compra.")
    recomptar = models.BooleanField(
        "cal recomptar", default=False,
        help_text="Es marca sol quan l'estoc queda en negatiu (s'ha lliurat més del que deia el programa). "
                  "Es desmarca en fer-ne un recompte.")

    conte_gluten = models.BooleanField("conté gluten", default=False)
    conte_lactosa = models.BooleanField("conté lactosa", default=False)
    es_halal = models.BooleanField(
        "és halal", default=False,
        help_text="Marqueu-ho si el producte és apte per a una família halal. Els productes que no són "
                  "aliments (neteja, higiene…) també es marquen.")
    alergens = models.CharField("al·lèrgens", max_length=200, blank=True,
                                help_text="Separats per comes. Ex.: cacauets, fruits secs")

    actiu = models.BooleanField("actiu", default=True)

    class Meta:
        verbose_name = "producte"
        verbose_name_plural = "productes"
        ordering = ["categoria__ordre", "codi"]

    def __str__(self):
        return f"{self.codi} · {self.nom} ({self.unitat})"

    def save(self, *args, **kwargs):
        if not self.codi_barres:
            self.codi_barres = None
        super().save(*args, **kwargs)

    @property
    def codi_base(self):
        """El codi sense la versió: LE01.6 → LE01."""
        return self.codi.split(".")[0]

    def marcar_recomptat(self):
        """Després d'un recompte d'inventari l'estoc torna a ser fiable."""
        if self.recomptar:
            Producte.objects.filter(pk=self.pk).update(recomptar=False)
            self.recomptar = False

    @property
    def codi_lectura(self):
        """Codi de barres del producte si en té; si no, el codi intern."""
        return self.codi_barres or self.codi

    def maxim_per(self, habitatge, config=None):
        """Unitats màximes per període per a aquest habitatge (None = sense límit, 0 = no en pot agafar).

        Regla: segons si l'habitatge és petit (fins a `llindar_tram` persones) o gran.
        """
        return self.max_gran if habitatge.es_gran(config) else self.max_petit

    def avisos_per(self, habitatge):
        """Avisos dietètics per a un habitatge concret."""
        avisos = []
        if habitatge.halal and not self.es_halal:
            avisos.append("No és halal")
        if habitatge.celiac and self.conte_gluten:
            avisos.append("Conté gluten")
        if habitatge.lactosa and self.conte_lactosa:
            avisos.append("Conté lactosa")
        if habitatge.alergies and self.alergens:
            al_hab = {a.strip().lower() for a in habitatge.alergies.split(",") if a.strip()}
            al_prod = {a.strip().lower() for a in self.alergens.split(",") if a.strip()}
            comuns = al_hab & al_prod
            if comuns:
                avisos.append("Al·lèrgen: " + ", ".join(sorted(comuns)))
        return avisos


class MovimentEstoc(models.Model):
    ENTRADA = "entrada"
    SORTIDA = "sortida"
    AJUST = "ajust"
    TIPUS = [(ENTRADA, "Entrada"), (SORTIDA, "Sortida a tenda"), (AJUST, "Ajust d'inventari")]

    producte = models.ForeignKey(Producte, on_delete=models.PROTECT,
                                 related_name="moviments", verbose_name="producte")
    tipus = models.CharField("tipus", max_length=10, choices=TIPUS)
    quantitat = models.IntegerField("quantitat", help_text="Positiu suma estoc, negatiu en resta.")
    origen = models.CharField("origen", max_length=60, blank=True,
                              help_text="Les opcions es configuren a Configuració.")
    nota = models.CharField("nota", max_length=200, blank=True)
    data = models.DateTimeField("data", default=timezone.now)
    usuari = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                               null=True, blank=True, verbose_name="usuari")
    lliurament = models.ForeignKey("Lliurament", on_delete=models.CASCADE, null=True, blank=True,
                                   related_name="moviments", verbose_name="lliurament")

    class Meta:
        verbose_name = "moviment d'estoc"
        verbose_name_plural = "moviments d'estoc"
        ordering = ["-data"]

    def __str__(self):
        signe = "+" if self.quantitat > 0 else ""
        return f"{self.get_tipus_display()} {signe}{self.quantitat} {self.producte.codi}"

    @classmethod
    def registrar(cls, producte, tipus, quantitat, usuari=None, **extra):
        """Crea el moviment i actualitza l'estoc del producte de manera segura.

        Si l'estoc queda en negatiu (a la tenda s'ha lliurat més del que deia el programa), el producte
        es marca perquè se'n faci un recompte.
        """
        with transaction.atomic():
            mov = cls.objects.create(producte=producte, tipus=tipus, quantitat=quantitat,
                                     usuari=usuari, **extra)
            Producte.objects.filter(pk=producte.pk).update(estoc=F("estoc") + quantitat)
            producte.refresh_from_db(fields=["estoc", "recomptar"])
            if producte.estoc < 0 and not producte.recomptar:
                Producte.objects.filter(pk=producte.pk).update(recomptar=True)
                producte.recomptar = True
                Activitat.registra(usuari, Activitat.ESTOC,
                                   f"L'estoc de {producte.codi} ha quedat a {producte.estoc}: cal recomptar-lo",
                                   f"/estoc/producte/{producte.pk}/")
        return mov


# ---------------------------------------------------------------------------
# Lliuraments a la tenda
# ---------------------------------------------------------------------------

class ErrorLliurament(Exception):
    """Error que s'ha de mostrar al voluntari (supera límit, sense punts, etc.)."""


class Lliurament(models.Model):
    OBERT = "obert"
    FINALITZAT = "finalitzat"
    ANULLAT = "anullat"
    ESTATS = [(OBERT, "En curs"), (FINALITZAT, "Finalitzat"), (ANULLAT, "Anul·lat")]

    # Si s'esborra la família, el lliurament es conserva anònim (habitatge buit).
    habitatge = models.ForeignKey(Habitatge, on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="lliuraments", verbose_name="habitatge")
    estat = models.CharField("estat", max_length=12, choices=ESTATS, default=OBERT)
    voluntari = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                  null=True, blank=True, verbose_name="voluntari")
    data_inici = models.DateTimeField("inici", default=timezone.now)
    data_finalitzacio = models.DateTimeField("finalitzat", null=True, blank=True)
    nota = models.CharField("nota", max_length=200, blank=True)

    class Meta:
        verbose_name = "lliurament"
        verbose_name_plural = "lliuraments"
        ordering = ["-data_inici"]

    def __str__(self):
        return f"Lliurament {self.pk} · {self.habitatge or 'habitatge esborrat'} · {self.data_inici:%d/%m/%Y}"

    @property
    def punts_total(self):
        return sum(l.quantitat * l.punts_unitat for l in self.linies.all())

    @property
    def unitats_total(self):
        return sum(l.quantitat for l in self.linies.all())

    # --- Validació --------------------------------------------------------

    def avis_maxim(self, producte, quantitat, config=None):
        """Text de l'avís si amb `quantitat` unitats a la cistella se supera el màxim per habitatge (o None)."""
        hab = self.habitatge
        if hab is None or quantitat <= 0:
            return None
        config = config or Configuracio.actual()
        maxim = producte.maxim_per(hab, config)
        if maxim is None:
            return None
        nom = f"«{producte.nom} – {producte.unitat}»"
        if maxim == 0:
            return f"{nom} no correspon a aquest habitatge ({'gran' if hab.es_gran(config) else 'petit'})."
        ja_agafades = hab.unitats_agafades(producte)
        total = ja_agafades + quantitat
        if total <= maxim:
            return None
        text = f"Supera el màxim de {nom}: {maxim} per període i se n'endurà {total}"
        if ja_agafades:
            text += f" ({ja_agafades} en lliuraments anteriors)"
        return text + "."

    def limits_superats(self, producte, quantitat, config):
        """Per què no hi pot haver `quantitat` unitats a la cistella, segons els límits que es fan complir
        (Tauler › Tenda i límits). Llista buida si es pot."""
        motius = []
        if config.limitar_maxim:
            avis = self.avis_maxim(producte, quantitat, config)
            if avis:
                motius.append(avis)
        if config.limitar_estoc and quantitat > max(0, producte.estoc):
            nom = f"«{producte.nom} – {producte.unitat}»"
            motius.append(f"No hi ha prou estoc de {nom}: només en queden {producte.estoc}." if producte.estoc > 0
                          else f"No queda estoc de {nom}.")
        return motius

    def comprovar(self, producte, quantitat_nova):
        """Comprova si el producte pot quedar amb `quantitat_nova` unitats en aquest lliurament.

        Llença ErrorLliurament si no es pot (punts, i l'estoc, el màxim o un producte no apte si la
        configuració diu que s'han de fer complir). Retorna una llista d'avisos que no impedeixen afegir-lo.
        """
        if quantitat_nova < 0:
            raise ErrorLliurament("La quantitat no pot ser negativa.")
        if not producte.actiu:
            raise ErrorLliurament(f"{producte.nom} no està actiu.")

        hab = self.habitatge
        if hab is None:
            raise ErrorLliurament("Aquest lliurament no té cap habitatge.")
        config = Configuracio.actual()
        actual = self.linies.filter(producte=producte).first()
        quantitat_actual = actual.quantitat if actual else 0
        diferencia = quantitat_nova - quantitat_actual

        # Límits que es fan complir. Treure'n sempre es pot, encara que la cistella ja els superi.
        if diferencia > 0:
            motius = self.limits_superats(producte, quantitat_nova, config)
            if motius:
                raise ErrorLliurament(" ".join(motius))

        # (c) Màxim d'unitats per habitatge: si no es fa complir, és un recordatori
        avisos = []
        if diferencia > 0:
            avis = self.avis_maxim(producte, quantitat_nova, config)
            if avis:
                avisos.append(avis)

        # Avisos dietètics (si la configuració diu que s'han de bloquejar)
        if diferencia > 0 and quantitat_actual == 0 and config.bloquejar_no_aptes:
            no_apte = producte.avisos_per(hab)
            if no_apte:
                raise ErrorLliurament(f"«{producte.nom}» no és apte per a aquest habitatge: {', '.join(no_apte)}.")

        # (b) Estoc: si no es fa complir, es pot afegir igualment. Les compres es fan en persona i, si el
        # programa diu que no en queda però n'hi ha al prestatge, l'estoc del programa està malament: quedarà
        # en negatiu i el producte es marcarà per recomptar.
        if diferencia > 0 and quantitat_actual <= producte.estoc < quantitat_nova:
            avisos.append(
                f"Segons el programa ja no queden unitats de «{producte.nom} – {producte.unitat}» "
                f"(estoc: {producte.estoc}). Es pot afegir igualment: l'estoc quedarà en negatiu i "
                "el producte es marcarà per recomptar.")

        # (a) Punts
        if diferencia > 0:
            punts_cistella = self.punts_total + diferencia * producte.punts
            disponibles = hab.punts_disponibles()
            if punts_cistella > disponibles:
                raise ErrorLliurament(
                    f"No hi ha prou punts: la cistella sumaria {punts_cistella} i l'habitatge "
                    f"en té {disponibles} de disponibles."
                )
        return avisos

    def posar_quantitat(self, producte, quantitat):
        """Fixa la quantitat d'un producte a la cistella (0 = treure'l).

        Retorna la llista d'avisos (p. ex. que se supera el màxim per habitatge).
        """
        if self.estat != self.OBERT:
            raise ErrorLliurament("Aquest lliurament ja està tancat.")
        avisos = self.comprovar(producte, quantitat)
        if quantitat == 0:
            self.linies.filter(producte=producte).delete()
            return avisos
        LiniaLliurament.objects.update_or_create(
            lliurament=self, producte=producte,
            defaults={"quantitat": quantitat, "punts_unitat": producte.punts},
        )
        return avisos

    def finalitzar(self, usuari=None):
        """Tanca el lliurament: descompta l'estoc i deixa constància dels punts gastats."""
        with transaction.atomic():
            lliu = Lliurament.objects.select_for_update().get(pk=self.pk)
            if lliu.estat != self.OBERT:
                raise ErrorLliurament("Aquest lliurament ja està tancat.")
            linies = list(lliu.linies.select_related("producte"))
            if not linies:
                raise ErrorLliurament("La cistella és buida.")
            if lliu.habitatge is None:
                raise ErrorLliurament("Aquest lliurament no té cap habitatge.")
            if lliu.punts_total > lliu.habitatge.punts_disponibles():
                raise ErrorLliurament("La cistella supera els punts disponibles.")
            # Els límits que es fan complir es tornen a mirar: mentrestant una altra família s'ha pogut endur
            # l'estoc. Els que no, no: si l'estoc queda en negatiu, el producte es marca per recomptar.
            config = Configuracio.actual()
            motius = [m for l in linies for m in lliu.limits_superats(l.producte, l.quantitat, config)]
            if motius:
                raise ErrorLliurament(" ".join(motius) + " Traieu-ne de la cistella per poder finalitzar.")
            for l in linies:
                MovimentEstoc.registrar(l.producte, MovimentEstoc.SORTIDA, -l.quantitat,
                                        usuari=usuari, lliurament=lliu)
            lliu.estat = self.FINALITZAT
            lliu.data_finalitzacio = timezone.now()
            if usuari and not lliu.voluntari:
                lliu.voluntari = usuari
            lliu.save()
        self.refresh_from_db()

    def anullar(self, usuari=None):
        """Anul·la un lliurament. Si ja estava finalitzat, retorna els productes a l'estoc."""
        with transaction.atomic():
            if self.estat == self.FINALITZAT:
                for l in self.linies.select_related("producte"):
                    MovimentEstoc.registrar(l.producte, MovimentEstoc.AJUST, l.quantitat,
                                            usuari=usuari, nota=f"Anul·lació del lliurament {self.pk}")
            self.estat = self.ANULLAT
            self.save()


class LiniaLliurament(models.Model):
    lliurament = models.ForeignKey(Lliurament, on_delete=models.CASCADE,
                                   related_name="linies", verbose_name="lliurament")
    producte = models.ForeignKey(Producte, on_delete=models.PROTECT, verbose_name="producte")
    quantitat = models.PositiveIntegerField("quantitat")
    punts_unitat = models.DecimalField(
        "punts per unitat", max_digits=7, decimal_places=2,
        help_text="Es guarden els punts del moment per si després canvien.")

    class Meta:
        verbose_name = "línia de lliurament"
        verbose_name_plural = "línies de lliurament"
        unique_together = [("lliurament", "producte")]

    def __str__(self):
        return f"{self.quantitat} × {self.producte}"

    @property
    def punts(self):
        return self.quantitat * self.punts_unitat


# ---------------------------------------------------------------------------
# Cites: quan ha de venir cada família a la tenda
# ---------------------------------------------------------------------------

class Cita(models.Model):
    PROGRAMADA = "programada"
    ATESA = "atesa"
    NO_PRESENTADA = "no_presentada"
    ANULLADA = "anullada"
    ESTATS = [(PROGRAMADA, "Programada"), (ATESA, "Atesa"), (NO_PRESENTADA, "No s'ha presentat"),
              (ANULLADA, "Anul·lada")]
    OCUPEN = (PROGRAMADA, ATESA)  # estats que compten com a famílies que vénen

    habitatge = models.ForeignKey(Habitatge, on_delete=models.CASCADE, related_name="cites",
                                  verbose_name="habitatge")
    data_hora = models.DateTimeField("dia i hora", db_index=True)
    estat = models.CharField("estat", max_length=20, choices=ESTATS, default=PROGRAMADA)
    nota = CampXifrat("nota", longitud=300, blank=True, default="")
    lliurament = models.ForeignKey(Lliurament, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+", verbose_name="lliurament")
    creat = models.DateTimeField("creada", auto_now_add=True)
    creat_per = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="+", verbose_name="creada per")

    class Meta:
        verbose_name = "cita"
        verbose_name_plural = "cites"
        ordering = ["data_hora", "id"]
        permissions = [("marcar_cites", "Pot marcar les cites com a ateses o no presentades")]

    def __str__(self):
        return f"{self.habitatge.codi} · {timezone.localtime(self.data_hora):%d/%m/%Y %H:%M}"

    @property
    def es_passada(self):
        return timezone.localdate(self.data_hora) < timezone.localdate()

    @classmethod
    def marcar_atesa(cls, lliurament):
        """En finalitzar un lliurament, la cita d'avui d'aquella família queda atesa."""
        if not lliurament.habitatge_id:
            return None
        avui = timezone.localdate()
        cita = (cls.objects.filter(habitatge_id=lliurament.habitatge_id, data_hora__date=avui,
                                   estat__in=[cls.PROGRAMADA, cls.NO_PRESENTADA])
                .order_by("data_hora").first())
        if cita:
            cita.estat, cita.lliurament = cls.ATESA, lliurament
            cita.save(update_fields=["estat", "lliurament"])
        return cita
