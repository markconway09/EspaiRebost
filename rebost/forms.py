"""Formularis de les pantalles de gestió (fora del panell d'administració)."""

import datetime
import re

from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.models import User
from django.utils import timezone

from . import permisos
from .models import Categoria, Cita, Configuracio, Habitatge, Preferencies, Producte, TramPunts


class FormulariBase(forms.ModelForm):
    """Afegeix classes perquè els camps es vegin bé a la tauleta."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for camp in self.fields.values():
            if isinstance(camp.widget, forms.CheckboxInput):
                camp.widget.attrs.setdefault("class", "casella")


class HabitatgeForm(FormulariBase):
    class Meta:
        model = Habitatge
        fields = ["codi", "nom_principal", "nom_suplent", "telefon", "actiu",
                  "adults", "seniors", "nens", "infants",
                  "halal", "celiac", "lactosa", "alergies",
                  "punts_periode", "periodicitat_mesos", "data_inici_periode",
                  "comentaris"]
        widgets = {
            "data_inici_periode": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    # Grups de camps per pintar el formulari en blocs
    SECCIONS = [
        ("Identificació", ["codi", "nom_principal", "nom_suplent", "telefon", "actiu"]),
        ("Composició de l'habitatge", ["adults", "seniors", "nens", "infants"]),
        ("Especificitats", ["halal", "celiac", "lactosa", "alergies"]),
        ("Punts i períodes", ["punts_periode", "periodicitat_mesos", "data_inici_periode"]),
        ("Comentaris", ["comentaris"]),
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nom in ("adults", "seniors", "nens", "infants"):
            self.fields[nom].widget.attrs.update({"min": 0, "inputmode": "numeric"})
        self.fields["comentaris"].widget = forms.Textarea(attrs={"rows": 3})

    def clean(self):
        dades = super().clean()
        if sum(dades.get(c) or 0 for c in ("adults", "seniors", "nens", "infants")) == 0:
            raise forms.ValidationError("L'habitatge ha de tenir com a mínim una persona.")
        return dades


class ProducteForm(FormulariBase):
    class Meta:
        model = Producte
        fields = ["categoria", "nom", "unitat", "codi_barres", "actiu",
                  "punts", "max_petit", "max_gran", "estoc_minim",
                  "conte_gluten", "conte_lactosa", "es_halal", "alergens"]

        widgets = {
            "punts": forms.NumberInput(attrs={"min": 0, "step": "0.5", "inputmode": "decimal"}),
            "estoc_minim": forms.NumberInput(attrs={"min": 0, "inputmode": "numeric"}),
            "max_petit": forms.NumberInput(attrs={"min": 0, "inputmode": "numeric", "placeholder": "Sense límit"}),
            "max_gran": forms.NumberInput(attrs={"min": 0, "inputmode": "numeric", "placeholder": "Sense límit"}),
        }

    # El codi es posa sol: o és un número nou de la categoria, o és una versió d'un producte que ja
    # existeix (LE01 → LE01.6) i només s'escriu el que va després del punt. Per si de cas, també es pot
    # escriure sencer a mà (l'última opció de la llista).
    CODI_ACTUAL, CODI_NOU, CODI_MANUAL = "actual", "nou", "manual"
    codi_de = forms.ChoiceField(label="codi", choices=[])
    versio = forms.CharField(
        label="versió (després del punt)", required=False, max_length=10,
        widget=forms.TextInput(attrs={"autocapitalize": "characters", "autocomplete": "off"}),
        help_text="Ex.: 6 per a un pack de 6, G per a la mida gran.")
    codi_manual = forms.CharField(
        label="codi escrit a mà", required=False, max_length=20,
        widget=forms.TextInput(attrs={"autocapitalize": "characters", "autocomplete": "off"}),
        help_text="El codi sencer, tal com ha de sortir a l'etiqueta. No pot ser el d'un altre producte.")

    # Només en crear un producte nou
    estoc_inicial = forms.IntegerField(
        label="estoc inicial", required=False, min_value=0,
        widget=forms.NumberInput(attrs={"min": 0, "inputmode": "numeric", "placeholder": "0"}),
        help_text="Unitats que ja hi ha al magatzem. Es registra com una entrada d'estoc.")
    origen = forms.ChoiceField(label="origen", required=False, choices=[])

    SECCIONS = [
        ("Producte", ["categoria", "codi_de", "versio", "codi_manual", "nom", "unitat", "codi_barres", "actiu"]),
        ("Punts i límits", ["punts", "max_petit", "max_gran", "estoc_minim"]),
        ("Informació dietètica", ["conte_gluten", "conte_lactosa", "es_halal", "alergens"]),
    ]
    SECCIONS_NOU = SECCIONS + [("Estoc inicial", ["estoc_inicial", "origen"])]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        config = Configuracio.actual()
        self.fields["origen"].choices = [("", "—")] + [(o, o) for o in config.llista_origens()]
        self.altres = {str(p.pk): p for p in Producte.objects.exclude(pk=self.instance.pk)}
        opcions = [(self.CODI_NOU, "Número nou")]
        if self.instance.pk:
            # En editar, el codi es manté si no es tria una altra cosa (ja és a les etiquetes de la prestatgeria)
            opcions.insert(0, (self.CODI_ACTUAL, f"{self.instance.codi} (el codi actual)"))
        opcions += [(pk, f"{p.codi} · {p.nom}") for pk, p in self.altres.items()]
        self.fields["codi_de"].choices = opcions + [(self.CODI_MANUAL, "Escriure el codi a mà…")]
        self.fields["codi_de"].help_text = ("Per a una altra versió d'un producte que ja existeix, "
                                            "trieu-lo a la llista (ex.: LE01 → LE01.6).")
        self.fields["max_petit"].label = f"màxim habitatge petit (fins a {config.llindar_tram} persones)"
        self.fields["max_gran"].label = f"màxim habitatge gran ({config.llindar_tram + 1} o més persones)"
        if self.instance.pk:
            del self.fields["estoc_inicial"]
            del self.fields["origen"]
        else:
            self.SECCIONS = self.SECCIONS_NOU

    @staticmethod
    def _net(text, exemple):
        text = text.strip().upper()
        if text and not re.fullmatch(r"[A-Z0-9]([A-Z0-9.,-]*[A-Z0-9])?", text):
            raise forms.ValidationError(f"Només lletres i números, sense espais ni accents (ex.: {exemple}).")
        return text

    # Si el camp està amagat (s'ha triat una altra opció), el que hi hagués quedat escrit no compta
    def clean_versio(self):
        if self.cleaned_data.get("codi_de") not in self.altres:
            return ""
        return self._net(self.cleaned_data["versio"].strip().lstrip("."), "6, G")

    def clean_codi_manual(self):
        if self.cleaned_data.get("codi_de") != self.CODI_MANUAL:
            return ""
        return self._net(self.cleaned_data["codi_manual"], "LE01.6")

    def clean(self):
        dades = super().clean()
        categoria, tria = dades.get("categoria"), dades.get("codi_de")
        if not categoria or not tria:
            return dades
        if tria == self.CODI_ACTUAL:
            dades["codi"] = self.instance.codi
        elif tria == self.CODI_NOU:
            dades["codi"] = categoria.seguent_codi()
        elif tria == self.CODI_MANUAL:
            self._posa_codi("codi_manual", "", "Escriviu el codi.")
        elif self.altres[tria].categoria_id != categoria.pk:
            self.add_error("codi_de", "Trieu un producte de la mateixa categoria.")
        else:
            base = self.altres[tria].codi_base
            self._posa_codi("versio", f"{base}.", f"Escriviu què va després del punt (ex.: {base}.6).")
        return dades

    def _posa_codi(self, camp, prefix, falta):
        """El codi és el prefix i el que s'ha escrit al camp, si és vàlid i no el té cap altre producte."""
        if camp not in self.cleaned_data:
            return  # ja té el seu propi error
        codi = prefix + self.cleaned_data[camp]
        if not self.cleaned_data[camp]:
            self.add_error(camp, falta)
        elif len(codi) > Producte._meta.get_field("codi").max_length:
            self.add_error(camp, f"El codi {codi} és massa llarg.")
        elif Producte.objects.filter(codi__iexact=codi).exclude(pk=self.instance.pk).exists():
            self.add_error(camp, f"Ja hi ha un producte amb el codi {codi}.")
        else:
            self.cleaned_data["codi"] = codi

    def save(self, commit=True):
        self.instance.codi = self.cleaned_data["codi"]
        return super().save(commit)


class ConfiguracioForm(FormulariBase):
    color_defecte = Configuracio._meta.get_field("color_principal").default

    class Meta:
        model = Configuracio
        fields = ["nom_programa", "nom_entitat", "color_principal", "mode_fosc",
                  "limitar_estoc", "limitar_maxim",
                  "llindar_tram", "infants_compten", "amagar_no_disponibles", "bloquejar_no_aptes",
                  "mostrar_habituals", "avis_poc_estoc", "periodicitat_defecte",
                  "dies_esgota_rapid", "dies_cobertura_compra", "origens"]
        widgets = {
            "color_principal": forms.TextInput(attrs={"type": "color"}),
            "mode_fosc": forms.CheckboxInput(attrs={"role": "switch"}),
            "limitar_estoc": forms.CheckboxInput(attrs={"role": "switch"}),
            "limitar_maxim": forms.CheckboxInput(attrs={"role": "switch"}),
            "origens": forms.Textarea(attrs={"rows": 6}),
        }

    SECCIONS = [
        ("Nom i aparença", ["nom_programa", "nom_entitat", "color_principal", "mode_fosc"]),
        ("Límits de la cistella", ["limitar_estoc", "limitar_maxim"]),
        ("Tenda i límits", ["llindar_tram", "infants_compten", "amagar_no_disponibles", "bloquejar_no_aptes",
                            "mostrar_habituals", "avis_poc_estoc"]),
        ("Famílies", ["periodicitat_defecte"]),
        ("Informes", ["dies_esgota_rapid", "dies_cobertura_compra"]),
        ("Estoc", ["origens"]),
    ]

    def clean_color_principal(self):
        color = self.cleaned_data["color_principal"].strip()
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise forms.ValidationError("Ha de ser un color en format #rrggbb.")
        return color.lower()

    def clean_llindar_tram(self):
        v = self.cleaned_data["llindar_tram"]
        if v < 1:
            raise forms.ValidationError("Com a mínim 1 persona.")
        return v

    def clean_origens(self):
        linies = [o.strip() for o in self.cleaned_data["origens"].splitlines() if o.strip()]
        if any(len(o) > 60 for o in linies):
            raise forms.ValidationError("Cada origen pot tenir com a màxim 60 caràcters.")
        return "\n".join(dict.fromkeys(linies))


class CategoriaForm(FormulariBase):
    class Meta:
        model = Categoria
        fields = ["codi", "nom", "descripcio", "color", "ordre"]
        widgets = {
            "codi": forms.TextInput(attrs={"autocapitalize": "characters", "autocomplete": "off"}),
            "color": forms.TextInput(attrs={"type": "color"}),
            "ordre": forms.NumberInput(attrs={"min": 0, "inputmode": "numeric"}),
        }
        help_texts = {
            "color": "Color dels botons de la tauleta i de la franja de les etiquetes de producte.",
        }

    SECCIONS = [("Categoria", ["codi", "nom", "descripcio", "color", "ordre"])]

    def clean_codi(self):
        codi = self.cleaned_data["codi"].strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{1,10}", codi):
            raise forms.ValidationError("Només lletres i números, sense espais (ex.: LE).")
        return codi

    def clean_color(self):
        color = self.cleaned_data["color"].strip()
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise forms.ValidationError("Ha de ser un color en format #rrggbb.")
        return color.lower()


TramsFormSet = forms.modelformset_factory(
    TramPunts, fields=["persones_min", "persones_max", "punts"], extra=1, can_delete=True,
    widgets={k: forms.NumberInput(attrs={"min": 0, "inputmode": "numeric"})
             for k in ("persones_min", "persones_max", "punts")})


# Camps de la configuració que surten a cada pàgina del tauler
PAGINES_CONFIG = {
    "general": [("Nom i aparença", ["nom_programa", "nom_entitat", "color_principal", "mode_fosc"])],
    "tenda": [("Límits de la cistella", ["limitar_estoc", "limitar_maxim"]),
              ("Tenda", ["llindar_tram", "infants_compten", "amagar_no_disponibles",
                         "bloquejar_no_aptes", "mostrar_habituals", "avis_poc_estoc"])],
    "families": [("Famílies noves", ["periodicitat_defecte"])],
    "cataleg": [("Entrades d'estoc", ["origens"]),
                ("Informes", ["dies_esgota_rapid", "dies_cobertura_compra"])],
}


def form_configuracio(pagina, *args, **kwargs):
    """Un ConfiguracioForm només amb els camps d'una pàgina del tauler."""
    blocs = PAGINES_CONFIG[pagina]
    camps = [c for _, noms in blocs for c in noms]
    classe = forms.modelform_factory(Configuracio, form=ConfiguracioForm, fields=camps)
    classe.SECCIONS = blocs
    return classe(*args, **kwargs)


class UsuariForm(forms.ModelForm):
    """Alta i edició d'un usuari: dades, rol (plantilla) i permisos un per un."""

    rol = forms.ChoiceField(label="rol", widget=forms.RadioSelect)
    permisos = forms.MultipleChoiceField(
        label="permisos", required=False, widget=forms.CheckboxSelectMultiple,
        choices=[(clau, text) for clau, (text, _a, _c) in permisos.INTERRUPTORS.items()])
    contrasenya1 = forms.CharField(label="contrasenya", required=False, strip=False,
                                   widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    contrasenya2 = forms.CharField(label="repetiu la contrasenya", required=False, strip=False,
                                   widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    tema = forms.ChoiceField(
        label="aparença", required=False,
        choices=[("", "Per defecte (la de Tauler › General)")] + Preferencies.TEMES,
        help_text="Mode clar, fosc o automàtic (com el dispositiu). La persona també ho pot canviar "
                  "ella mateixa des del seu menú.")

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "is_active"]
        labels = {"username": "nom d'usuari", "first_name": "nom", "last_name": "cognoms",
                  "is_active": "actiu (pot entrar al programa)"}
        help_texts = {"username": "El que s'escriu per entrar. Lletres, números i . @ + - _",
                      "is_active": "Desmarqueu-ho en lloc d'esborrar l'usuari: així es conserva qui ha fet cada lliurament."}

    def __init__(self, *args, editor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.editor = editor
        u = self.instance
        nou = u.pk is None
        self.es_ell_mateix = bool(editor and u.pk and u.pk == editor.pk)
        self.fields["username"].widget.attrs.update({"autocapitalize": "none", "autocomplete": "off"})
        self.fields["is_active"].widget.attrs["class"] = "casella"

        opcions = [(permisos.ADMINISTRADOR, "Administrador")]
        opcions += [(clau, text) for clau, (_g, text, _d, _i) in permisos.ROLS.items()]
        opcions += [(permisos.PERSONALITZAT, "Personalitzat")]
        self.fields["rol"].choices = opcions
        self.pot_fer_admins = bool(editor and editor.is_superuser) and not self.es_ell_mateix

        if nou:
            self.initial.setdefault("rol", "voluntariat")
            self.initial.setdefault("permisos", permisos.ROLS["voluntariat"][3])
            self.fields["contrasenya1"].required = self.fields["contrasenya2"].required = True
        else:
            self.initial["rol"] = permisos.rol_de(u)
            self.initial["permisos"] = permisos.interruptors_de(u)
            self.initial["tema"] = Preferencies.tema_de(u)
            self.fields["contrasenya1"].label = "nova contrasenya"
            self.fields["contrasenya1"].help_text = "Deixeu-ho en blanc per no canviar-la."
        if self.es_ell_mateix:
            self.fields["is_active"].disabled = True
            self.fields["is_active"].help_text = "No us podeu desactivar a vosaltres mateixos."
        self.SECCIONS = [
            ("Persona", ["username", "first_name", "last_name", "tema", "is_active"]),
            ("Contrasenya", ["contrasenya1", "contrasenya2"]),
        ]

    def clean_rol(self):
        rol = self.cleaned_data["rol"]
        abans = permisos.rol_de(self.instance) if self.instance.pk else None
        if (rol == permisos.ADMINISTRADOR) != (abans == permisos.ADMINISTRADOR) and not self.pot_fer_admins:
            if self.es_ell_mateix:
                raise forms.ValidationError("No podeu canviar el vostre propi rol d'administrador.")
            raise forms.ValidationError("Només un administrador pot fer o desfer administradors.")
        return rol

    def clean(self):
        dades = super().clean()
        if (self.es_ell_mateix and not self.editor.is_superuser
                and "administrar" not in (dades.get("permisos") or [])):
            self.add_error("permisos", "No us podeu treure a vosaltres mateixos el permís de gestionar usuaris.")
        c1, c2 = dades.get("contrasenya1"), dades.get("contrasenya2")
        if c1 or c2:
            if c1 != c2:
                self.add_error("contrasenya2", "Les dues contrasenyes no coincideixen.")
            else:
                provisional = User(username=dades.get("username") or "", first_name=dades.get("first_name") or "",
                                   last_name=dades.get("last_name") or "")
                try:
                    password_validation.validate_password(c1, provisional)
                except forms.ValidationError as e:
                    self.add_error("contrasenya1", e)
        return dades

    def save(self, commit=True):
        u = super().save(commit=False)
        if self.cleaned_data.get("contrasenya1"):
            u.set_password(self.cleaned_data["contrasenya1"])
        if commit:
            u.save()
            permisos.aplicar(u, self.cleaned_data["rol"], self.cleaned_data.get("permisos") or [])
            Preferencies.objects.update_or_create(usuari=u, defaults={"tema": self.cleaned_data.get("tema") or ""})
        return u

    def arees(self):
        """Interruptors agrupats per àrea, amb el seu estat, per pintar-los a la plantilla."""
        marcats = set(self.data.getlist("permisos") if self.is_bound else self.initial.get("permisos") or [])
        return [(area, [{"clau": clau, "text": text, "ajuda": ajuda, "marcat": clau in marcats}
                        for clau, text, ajuda, _c in items])
                for area, items in permisos.AREES]


class HorarisForm(FormulariBase):
    dies = forms.MultipleChoiceField(
        label="dies que s'atén", widget=forms.CheckboxSelectMultiple,
        choices=[("1", "Dilluns"), ("2", "Dimarts"), ("3", "Dimecres"), ("4", "Dijous"), ("5", "Divendres"),
                 ("6", "Dissabte"), ("7", "Diumenge")])

    class Meta:
        model = Configuracio
        fields = ["hora_obertura", "hora_tancament", "minuts_cita"]
        widgets = {
            "hora_obertura": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "hora_tancament": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "minuts_cita": forms.NumberInput(attrs={"min": 5, "step": 5, "inputmode": "numeric"}),
        }

    SECCIONS = [("Quan s'atén", ["dies", "hora_obertura", "hora_tancament"]),
                ("Hores de les cites", ["minuts_cita"])]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["dies"] = [str(d) for d in self.instance.llista_dies_atencio()]

    def clean(self):
        dades = super().clean()
        a, b = dades.get("hora_obertura"), dades.get("hora_tancament")
        if a and b and a >= b:
            self.add_error("hora_tancament", "Ha de ser més tard que l'hora d'obertura.")
        if dades.get("minuts_cita") is not None and dades["minuts_cita"] < 5:
            self.add_error("minuts_cita", "Com a mínim 5 minuts.")
        return dades

    def save(self, commit=True):
        self.instance.dies_atencio = ",".join(sorted(self.cleaned_data["dies"]))
        return super().save(commit)


class CitaForm(FormulariBase):
    data = forms.DateField(label="dia", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    hora = forms.TimeField(label="hora", widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"))

    class Meta:
        model = Cita
        fields = ["estat", "nota"]
        widgets = {"nota": forms.TextInput()}

    SECCIONS = [("Cita", ["data", "hora", "estat", "nota"])]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            local = timezone.localtime(self.instance.data_hora)
            self.initial.setdefault("data", local.date())
            self.initial.setdefault("hora", local.time().replace(second=0, microsecond=0))
        self.fields["nota"].help_text = "Opcional. Es guarda xifrada."

    def save(self, commit=True):
        self.instance.data_hora = timezone.make_aware(
            datetime.datetime.combine(self.cleaned_data["data"], self.cleaned_data["hora"]))
        return super().save(commit)


def seccions(form):
    """Retorna [(títol, [camps lligats]), ...] per a la plantilla."""
    return [(titol, [form[nom] for nom in noms]) for titol, noms in form.SECCIONS]
