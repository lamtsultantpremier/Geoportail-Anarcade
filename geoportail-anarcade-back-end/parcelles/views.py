from .permissions import IsSuperAdmin, SuperAdminSeulement
from datetime import datetime
import pandas as pd
from rest_framework import status
import json
import os
from django.http import FileResponse
import re
from django.db.models import OuterRef, Subquery, CharField
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
import shutil
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
import base64
from django.db.models.functions import Coalesce

from django.db import connection
from django.db.models import Avg
import csv
from datetime import date

from django.db.models import Q,Count,Sum
from rest_framework.pagination import PageNumberPagination
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse

from django.views.decorators.http import require_GET
from rest_framework.decorators import api_view
from rest_framework.response import Response
from django.conf import settings
from .models import (
    Region,
    Departement,
    SousPrefecture,
    Localite,
    Quartier,
    ParcelleCorrecte,
    District,
    Enquete,
    Georeferencement,
    Exploitant,
    ParcelleIncorrecte,
    Denombrement, 
    MilieuResidence,
    Menage, 
    ZoneDenombrement,
    Denombrement, 
    PieceJustificatif,
    ParcelleInfo,
    AuthUser,
    Campagne, 
    ModeFaireValoir, 
    NiveauInstruction,
    RoleDroit,
    JournalActivite, 
    Parametre,
    AppVersion,
    ImportLot, ImportParcelle,
    ImportExcelLot, StagingParcelleExcel,
    StagingExploitantExcel, StagingDenombrementExcel,
    SynchronisationMatch,
    Enqueteur
)

import re
import subprocess
from pathlib import Path
from django.contrib.auth import authenticate
from django.contrib.auth.models import Group, User
from rest_framework.authtoken.models import Token
from rest_framework.decorators import authentication_classes, permission_classes
from rest_framework.permissions import AllowAny, BasePermission

from django.db.models import Func, TextField
from django.shortcuts import get_object_or_404
from parcelles.pagination import (
    ParcellePagination,
    ExploitantPagination,
    DenombrementPagination,
    MenagePagination)
from decimal import Decimal, InvalidOperation
from django.db.models import Case, Count, DecimalField, Sum, Value, When
from django.db.models.functions import Cast, Replace
from django.db.models import BooleanField, FloatField

from collections import Counter
from datetime import date

from django.db.models import IntegerField
from django.db.models.functions import TruncMonth

# Import for geometry
import io
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape
import shapefile  # pyshp
from django.core.files.storage import default_storage
from django.core.files.base import ContentFile

from django.db import IntegrityError, transaction,connection
from django.utils import timezone
from .models import ImportLot, ImportParcelle
from collections import defaultdict




class AsGeoJSON(Func):
    function = "ST_AsGeoJSON"
    output_field = TextField()

def droit_ecriture(nom):
    """Lecture avec voir_donnees_validees ; écriture avec voir_donnees_validees ET `nom`."""
    class P(BasePermission):
        message = "Droit insuffisant."

        def has_permission(self, request, view):
            u = request.user
            if not (u and u.is_authenticated and u.is_active):
                return False
            if not a_droit(u, "voir_donnees_validees"):
                return False
            return request.method in ("GET", "HEAD", "OPTIONS") or a_droit(u, nom)
    return P


def droit(nom):
    """Classe de permission DRF : l'utilisateur connecté doit avoir ce droit."""
    class Permission(BasePermission):
        message = "Droit insuffisant."

        def has_permission(self, request, view):
            u = request.user
            return bool(u and u.is_authenticated and u.is_active and a_droit(u, nom))
    return Permission


@api_view(['GET'])
def district_avec_exploitants(request):
   districts=District.objects.filter(region__departement__sousprefecture__localite__quartier__menage__exploitant__isnull=False)\
                                    .annotate(geojson=AsGeoJSON("geo_dist"))\
                                    .values("id_dist", "lib_dist", "geo_dist","geojson")\
                                    .distinct()\
                                    .order_by("lib_dist")
   return Response([
       {
            "id_dist": district["id_dist"],
            "lib_dist": district["lib_dist"],
            # "geometry": json.loads(district["geojson"]) if district["geojson"] else None,
      }
    for district in districts
   ])

@api_view(['GET'])
def get_regions_from_district(request,id_dist):
    district= get_object_or_404(District,id_dist=id_dist)

    regions=Region.objects.filter(
         id_dist=district.id_dist,
         departement__sousprefecture__localite__quartier__menage__exploitant__isnull=False,
    ).annotate(geojson=AsGeoJSON("geom_reg"))\
    .values("id_reg", "lib_reg","geojson")\
    .distinct()\
    .order_by("lib_reg")

    return Response(

       {
        "district":{
            "id":district.id_dist,
            "nom":district.lib_dist
        },
        "regions":[{
        "id_reg":region["id_reg"],
        "lib_reg":region["lib_reg"],
        # "geometry":json.loads(region["geojson"]) if region["geojson"] else None
      }for region in regions]
      }
     

    )
@api_view(['GET'])
def get_departments_from_region(request,id_reg):

    region = get_object_or_404(Region,id_reg=id_reg)

    departements=Departement.objects.filter(
        id_reg=region.id_reg, 
        sousprefecture__localite__quartier__menage__exploitant__isnull=False,
    ).annotate(geojson=AsGeoJSON("geom_dept"))\
    .distinct()\
    .values("id_dept","lib_dept","geojson")

    return Response(
        
        {
            "region":{
                "id":region.id_reg,
                "nom":region.lib_reg
            },
            "departements":[
            {
            "id_dept": departement["id_dept"],
            "lib_dept":departement["lib_dept"],
        #   "geometry":json.loads(departement["geojson"]) if departement["geojson"] else None
          } for departement in departements
        ]}
    )
@api_view()
def get_sous_pref_from_departements(request,id_dept):
    departement = get_object_or_404(Departement, id_dept=id_dept)

    sousprefectures = (
        SousPrefecture.objects
        .filter(id_dept=departement.id_dept,
                localite__quartier__menage__exploitant__isnull=False,)
        .annotate(geojson=AsGeoJSON('geo_s_pref'))
        .distinct()
        .values("id_s_pref", "lib_s_pref","geojson")
        .order_by("lib_s_pref")
    )

    return Response({
        "departement": {
            "id": departement.id_dept,
            "nom": departement.lib_dept,
        },
        "sousprefectures": [{
            "id_sp":sousprefecture["id_s_pref"],
            "nom":sousprefecture["lib_s_pref"],
            # "geometry":json.loads(sousprefecture["geojson"]) if sousprefecture["geojson"] else None
        } for sousprefecture in sousprefectures 
        ],
    })

@api_view(['GET'])
def get_loc_from_sous_pref(request,id_spf):
    sous_prefecture = get_object_or_404(SousPrefecture,id_s_pref=id_spf)

    localites = Localite.objects\
                        .filter(id_s_pref=sous_prefecture.id_s_pref,
                                quartier__menage__exploitant__isnull=False)\
                        .annotate(geojson=AsGeoJSON("geo_loc"))\
                        .distinct()\
                        .values("id_loc",
                                "lib_loc",
                                "geojson",
                                "id_zone_denombrement",
                                "id_zone_denombrement__code_zone")\
                        .order_by("lib_loc")
    resultat = [
        {
            "id": localite["id_loc"],
            "nom": localite["lib_loc"],
            "code_zone_denombrement" : localite["id_zone_denombrement__code_zone"] if localite["id_zone_denombrement"] else None
        } for localite in localites
    ]
    return Response({
        "sous_prefecture":{
            "id":sous_prefecture.id_s_pref,
            "nom": sous_prefecture.lib_s_pref,
            },
        "localites":[
            {
                "id": localite["id_loc"],
                "nom": localite["lib_loc"],
                "code_zone_denombrement" : localite["id_zone_denombrement__code_zone"] if localite["id_zone_denombrement"] else None
            } for localite in localites
            ]      
    }
    )
@api_view(["GET"])
def quarter_from_locality(request, localite_id):
    localite = get_object_or_404(Localite, id_loc=localite_id)

    quartiers = (
        Quartier.objects
        .filter(
            id_loc=localite.id_loc,
            menage__exploitant__isnull=False,
        )
        .values("id_quar", "lib_quar")
        .distinct()
        .order_by("lib_quar")
    )

    return Response({
        "localite": {
            "id": localite.id_loc,
            "nom": localite.lib_loc,
        },
        "quartiers": list(quartiers),
    })

@api_view(["GET"])
def districts_concerned(request):
      districts = (
        District.objects
        .filter(
            region__departement__sousprefecture__localite__quartier__menage__exploitant__parcellecorrecte__isnull=False
        )
        .values("id_dist", "lib_dist")
        .distinct()
        .order_by("lib_dist")
    )

      return Response(list(districts))



@api_view(["GET"])
def parcelles_par_district(request, district_id):
    district = get_object_or_404(District, id_dist=district_id)

    parcelles = (
        ParcelleCorrecte.objects
        .filter(
            id_expl__id_men__id_quar__id_loc__id_s_pref__id_dept__id_reg__id_dist=district.id_dist
        )
        .select_related(
            "id_expl",
            "id_enqt",
            "id_expl__id_men",
        )
        .order_by("id_parc")
    )

    resultat = [
        {
            "id": parcelle.id_parc,
            "code": parcelle.code_parc,
            "annee_mise_place": parcelle.annee_mise_place,
            "geom_parc": parcelle.geom_parc,
            "superficie_tracee": parcelle.superficie_tracee,
            "exploitant": {
                "id": parcelle.id_expl.id_expl,
                "code": parcelle.id_expl.code_expl,
                "nom": parcelle.id_expl.nom_expl,
                "prenom": parcelle.id_expl.pren_expl,
                "contacts": parcelle.id_expl.contacts,
            },
            "enqueteur": (
                {
                    "id": parcelle.id_enqt.id_enqt,
                    "nom": parcelle.id_enqt.nom_pren_enqt,
                    "contact": parcelle.id_enqt.cont_enqt,
                }
                if parcelle.id_enqt
                else None
            ),
        }
        for parcelle in parcelles
    ]

    return Response({
        "district": {
            "id": district.id_dist,
            "nom": district.lib_dist,
        },
        "parcelles": resultat,
    })




# Chemin depuis ParcelleCorrecte jusqu'à chaque niveau géographique.
# Chaque chemin mène à la clé primaire de l'objet géographique.
CHEMINS_GEO = {
    "region": (
        "id_expl__id_men__id_quar__id_loc__id_s_pref"
        "__id_dept__id_reg__id_reg"
    ),
    "departement": (
        "id_expl__id_men__id_quar__id_loc__id_s_pref"
        "__id_dept__id_dept"
    ),
    "sous_prefecture": (
        "id_expl__id_men__id_quar__id_loc__id_s_pref"
        "__id_s_pref"
    ),
    "localite": (
        "id_expl__id_men__id_quar__id_loc__id_loc"
    ),
    "quartier": (
        "id_expl__id_men__id_quar__id_quar"
    ),
}

# Champs utilisés pour retrouver le nom et l'identifiant de chaque niveau.
MODELES_GEO = {
    "region": (Region, "id_reg", "lib_reg"),
    "departement": (Departement, "id_dept", "lib_dept"),
    "sous_prefecture": (SousPrefecture, "id_s_pref", "lib_s_pref"),
    "localite": (Localite, "id_loc", "lib_loc"),
    "quartier": (Quartier, "id_quar", "lib_quar"),
}

# Pour chaque filtre fourni, le chemin partant de ParcelleCorrecte.
CHEMINS_FILTRES = {
    "region_id": "id_expl__id_men__id_quar__id_loc__id_s_pref__id_dept__id_reg__id_reg",
    "departement_id": "id_expl__id_men__id_quar__id_loc__id_s_pref__id_dept__id_dept",
    "sous_prefecture_id": "id_expl__id_men__id_quar__id_loc__id_s_pref__id_s_pref",
    "localite_id": "id_expl__id_men__id_quar__id_loc__id_loc",
    "quartier_id": "id_expl__id_men__id_quar__id_quar",
}

SUPERFICIE_VALIDE = r"^[0-9]+([.,][0-9]+)?$"
DECIMAL_HA = DecimalField(max_digits=14, decimal_places=6)
def avec_superficie(queryset):
    """
    Ajoute `superficie_ha` : le texte "0,357" converti en nombre.
    Les valeurs absentes ou illisibles donnent NULL (pas d'erreur SQL).
    """
    return queryset.annotate(
        superficie_ha=Case(
            When(
                superficie_tracee__regex=SUPERFICIE_VALIDE,
                then=Cast(
                    Replace("superficie_tracee", Value(","), Value(".")),
                    DECIMAL_HA,
                ),
            ),
            default=None,
            output_field=DECIMAL_HA,
        )
    )


def lire_decimal(valeur):
    """Convertit un paramètre d'URL en Decimal, ou None s'il est invalide."""
    try:
        return Decimal(str(valeur).replace(",", "."))
    except (InvalidOperation, TypeError):
        return None




def liste_valeurs(params, cle):
    """'3,7,12' → ['3', '7', '12'] (seuls les entiers sont gardés)."""
    brut = params.get(cle, "") or ""
    return [v.strip() for v in brut.split(",") if v.strip().isdigit()]

def parcelles_filtrees(params):
    """Renvoie les parcelles correspondant aux filtres géographiques reçus."""
    queryset = ParcelleCorrecte.objects.select_related(
        "id_expl",
        "id_expl__id_men",
        "id_expl__id_men__id_quar",
        "id_expl__id_men__id_quar__id_loc",
        "id_expl__id_men__id_quar__id_loc__id_s_pref",
        "id_expl__id_men__id_quar__id_loc__id_s_pref__id_dept",
        "id_expl__id_men__id_quar__id_loc__id_s_pref__id_dept__id_reg",
        "id_enqt",
    )

    for parametre, chemin in CHEMINS_FILTRES.items():
        valeurs = liste_valeurs(params, parametre)
        if valeurs:
            queryset = queryset.filter(**{f"{chemin}__in": valeurs})

    queryset = avec_superficie(queryset)
    sup_min = lire_decimal(params.get("superficie_min"))
    sup_max = lire_decimal(params.get("superficie_max"))
    if sup_min is not None:
        queryset = queryset.filter(superficie_ha__gte=sup_min)
    if sup_max is not None:
        queryset = queryset.filter(superficie_ha__lte=sup_max)

    return queryset


def options_geographiques(request, niveau):
    """
    Endpoint interne commun aux listes de régions, départements,
    sous-préfectures, localités et quartiers.
    """
    if niveau not in MODELES_GEO:
        return Response({"detail": "Niveau géographique inconnu."}, status=400)

    # Les options sont calculées à partir des parcelles qui correspondent
    # aux filtres déjà sélectionnés.
    parcelles = parcelles_filtrees(request.query_params)
    chemin = CHEMINS_GEO[niveau]

    ids = (
        parcelles
        .values_list(chemin, flat=True)
        .distinct()
    )

    modele, champ_id, champ_nom = MODELES_GEO[niveau]

    objets = (
        modele.objects
        .filter(**{f"{champ_id}__in": ids})
        .values(champ_id, champ_nom)
        .order_by(champ_nom)
    )

    return Response([
        {
            "id": objet[champ_id],
            "nom": objet[champ_nom],
        }
        for objet in objets
    ])


@api_view(["GET"])
def liste_regions_avec_parcelles(request):
    return options_geographiques(request, "region")


@api_view(["GET"])
def liste_departements_avec_parcelles(request):
    return options_geographiques(request, "departement")


@api_view(["GET"])
def liste_sous_prefectures_avec_parcelles(request):
    return options_geographiques(request, "sous_prefecture")


@api_view(["GET"])
def liste_localites_avec_parcelles(request):
    return options_geographiques(request, "localite")


@api_view(["GET"])
def liste_quartiers_avec_parcelles(request):
    return options_geographiques(request, "quartier")


@api_view(["GET"])
def liste_parcelles(request):
    """
    Renvoie les parcelles correspondant aux filtres, avec les informations
    de l'exploitant, de l'enquêteur et la géométrie.
    """
    parcelles = (
        parcelles_filtrees(request.query_params)
        .annotate(geojson=AsGeoJSON("geom_parc"))
        .order_by("id_parc")
    )

    resultat = []

    pagination = ParcellePagination()
    page = pagination.paginate_queryset(parcelles,request)

    for parcelle in page:
        # ST_AsGeoJSON renvoie du JSON sous forme de texte.
        # json.loads le convertit en objet JSON dans la réponse de l'API.
        try:
            geometrie = json.loads(parcelle.geojson) if parcelle.geojson else None
        except (TypeError, json.JSONDecodeError):
            geometrie = None

        exploitant = parcelle.id_expl
        enqueteur = parcelle.id_enqt

        resultat.append({
            "id": parcelle.id_parc,
            "code": parcelle.code_parc,
            "annee_mise_place": parcelle.annee_mise_place,
            "superficie_tracee": parcelle.superficie_tracee,
            "geometry": geometrie,
            "exploitant": {
                "id": exploitant.id_expl,
                "code": exploitant.code_expl,
                "nom": exploitant.nom_expl,
                "prenom": exploitant.pren_expl,
                "contacts": exploitant.contacts,
            },
            "enqueteur": (
                {
                    "id": enqueteur.id_enqt,
                    "nom": enqueteur.nom_pren_enqt,
                    "contact": enqueteur.cont_enqt,
                }
                if enqueteur
                else None
            ),
        })

    return pagination.get_paginated_response(resultat)

@api_view(["GET"])
def stats_parcelles(request):
    """Compteurs globaux pour les filtres reçus."""
    resume = parcelles_filtrees(request.query_params).aggregate(
        parcelles=Count("id_parc"),
        exploitants=Count("id_expl", distinct=True),
        hectares=Sum("superficie_ha"),
    )
    return Response({
        "parcelles": resume["parcelles"],
        "exploitants": resume["exploitants"],
        "hectares": round(float(resume["hectares"] or 0), 2),
    })

# ── Carte ──────────────────────────────────────────────────────────

class CoordX(Func):
    """Longitude d'un point situé à l'intérieur de la parcelle."""
    template = "ST_X(ST_PointOnSurface(%(expressions)s))"
    output_field = FloatField()


class CoordY(Func):
    """Latitude d'un point situé à l'intérieur de la parcelle."""
    template = "ST_Y(ST_PointOnSurface(%(expressions)s))"
    output_field = FloatField()


class GeoJSONSimplifie(Func):
    """Géométrie allégée (tolérance ≈ 2 m, 6 décimales) pour l'affichage."""
    template = "ST_AsGeoJSON(ST_SimplifyPreserveTopology(%(expressions)s, 0.00002), 6)"
    output_field = TextField()


LIMITE_POLYGONES = 1500


@api_view(["GET"])
def points_parcelles(request):
    """
    Un point par parcelle (format compact) : [id, code, lng, lat].
    Respecte tous les filtres, sans pagination.
    """
    lignes = (
        parcelles_filtrees(request.query_params)
        .filter(geom_parc__isnull=False)
        .annotate(lng=CoordX("geom_parc"), lat=CoordY("geom_parc"))
        .values_list("id_parc", "code_parc", "lng", "lat")
        .order_by()
    )
    points = [
        [id_parc, code, round(lng, 5), round(lat, 5)]
        for id_parc, code, lng, lat in lignes
        if lng is not None and lat is not None
    ]
    return Response({"count": len(points), "points": points})


@api_view(["GET"])
def polygones_parcelles(request):
    """
    Polygones des parcelles qui touchent la zone `bbox=ouest,sud,est,nord`.
    Accepte les mêmes filtres que les autres endpoints.
    """
    try:
        ouest, sud, est, nord = (
            float(v) for v in request.query_params.get("bbox", "").split(",")
        )
    except ValueError:
        return Response({"detail": "bbox attendu : ouest,sud,est,nord"}, status=400)

    lignes = list(
        parcelles_filtrees(request.query_params)
        .filter(geom_parc__isnull=False)
        .extra(
            where=[
                "ST_Intersects(parcelle_correcte.geom_parc, "
                "ST_MakeEnvelope(%s, %s, %s, %s, 4326))"
            ],
            params=[ouest, sud, est, nord],
        )
        .annotate(geojson=GeoJSONSimplifie("geom_parc"))
        .values_list("id_parc", "code_parc", "geojson")
        .order_by("id_parc")[: LIMITE_POLYGONES + 1]
    )

    tronque = len(lignes) > LIMITE_POLYGONES
    features = [
        {
            "type": "Feature",
            "geometry": json.loads(geojson) if geojson else None,
            "properties": {"id": id_parc, "code": code},
        }
        for id_parc, code, geojson in lignes[:LIMITE_POLYGONES]
    ]
    return Response({
        "type": "FeatureCollection",
        "truncated": tronque,
        "features": features,
    })

# ── Fiche d'une parcelle ───────────────────────────────────────────

def _suivre(objet, *chemin):
    """Suit une chaîne d'attributs en s'arrêtant proprement sur un None."""
    for nom in chemin:
        if objet is None:
            return None
        objet = getattr(objet, nom, None)
    return objet


def _iso(date):
    return date.isoformat() if date else None


def _url_photo(lien):
    """Lien de photo utilisable par le navigateur (relatif à MEDIA_URL si besoin)."""
    if not lien or not lien.strip():
        return None
    lien = lien.strip()
    if lien.startswith(("http://", "https://")):
        return lien
    return settings.MEDIA_URL.rstrip("/") + "/" + lien.lstrip("/")


# (clé de sortie, champ de parcelle_info, champ équivalent de parcelle_correcte)
CHAMPS_DETAIL_PARCELLE = [
    ("surface_utilisee", "surface_utilise", "surface_utilise"),
    ("jachere", "superficie_mise_en_jachere", "surface_mis_en_jachere"),
    ("en_production", "superficie_en_production", "superficie_en_production"),
    ("non_en_production", "superficie_non_en_production", "superficie_non_en_production"),
    ("culture_principale", "anarcade_culture_principal", "anarcade_culture_principal"),
    ("culture_associee", "culture_associe", "culture_associe"),
    ("nb_entretiens", "nb_entretiens_par_campagne", "nb_entretiens_par_campagne"),
    ("provenance_plants", "provenance_materiel_vegetal", "provenance_materiel_vegetal"),
    ("certification", "certification", "certification"),
    ("acces_conseil", "access_service_conseil", "access_service_conseil"),
    ("service_conseil", "service_conseil_utilise", "service_conseil_utilise"),
    ("rehabilitation", "rehabilitation_effectue", "rehabilitation_effectue"),
    ("sup_rehabilitee", "superficie_rehabilite", "superficie_rehabilite"),
    ("engrais", "utilisation_engrais", "utilisation_engrais"),
    ("phyto", "traitement_phytosanitaire", "traitement_phytosanitaire"),
    ("prix_engrais", "prix_engrais", "prix_engrais"),
    ("prix_entretien", "prix_entretien_parcelle", "prix_entretien_parcelle"),
    ("prix_pesticide", "prix_persticide", "prix_persticide"),
    ("prix_materiel", "prix_materiel_agricole", "prix_materiel_agricole"),
    ("effectif_permanent", "effectif_permanent", "effectif_permanent"),
    ("frequence_permanent", "frequence_permanent", None),
    ("salaire_permanent", "salaire_main_oeuvre_permanent", "salaire_main_oeuvre_permanent"),
    ("effectif_contractuel", "effectif_contractuel", "effectif_contractuel"),
    ("frequence_contractuel", "nb_frequence_contractuel", "nb_frequence_contractuel"),
    ("zone_interdite", "parcelle_zone_interdite", "parcelle_zone_interdite"),
]


def _details_parcelle(parcelle, info):
    """Détails agronomiques : parcelle_info en priorité, parcelle_correcte en secours."""
    out = {}
    for cle, champ_info, champ_correcte in CHAMPS_DETAIL_PARCELLE:
        valeur = getattr(info, champ_info, None) if info else None
        if valeur in (None, "") and champ_correcte:
            valeur = getattr(parcelle, champ_correcte, None)
        out[cle] = valeur
    return out


@api_view(["GET"])
def fiche_parcelle(request, id_parc):
    """Parcelle + localisation + exploitant + enquêteur + enquête, en un appel."""
    queryset = (
        avec_superficie(ParcelleCorrecte.objects)
        .select_related(
            "id_mode",
            "id_enqt",
            "id_expl",
            "id_expl__id_niv",
            "id_expl__id_men",
            "id_expl__id_men__id_quar__id_loc__id_s_pref"
            "__id_dept__id_reg__id_dist",
        )
        .annotate(lng=CoordX("geom_parc"), lat=CoordY("geom_parc"),geojson=GeoJSONSimplifie("geom_parc"),)
    )
    parcelle = get_object_or_404(queryset, id_parc=id_parc)

    exploitant = parcelle.id_expl
    enqueteur = parcelle.id_enqt
    menage = exploitant.id_men
    quartier = _suivre(menage, "id_quar")
    localite = _suivre(quartier, "id_loc")
    sous_pref = _suivre(localite, "id_s_pref")
    departement = _suivre(sous_pref, "id_dept")
    region = _suivre(departement, "id_reg")
    district = _suivre(region, "id_dist")

    # Enquête menée auprès de cet exploitant (par cet enquêteur s'il est connu)
    enquetes = Enquete.objects.filter(id_expl=exploitant.id_expl)
    if enqueteur:
        enquetes = enquetes.filter(id_enqt=enqueteur.id_enqt)
    enquete = enquetes.order_by("-date_enq").first()

    georef = (
        Georeferencement.objects.filter(id_parc=parcelle.id_parc)
        .order_by("-date_geor")
        .first()
    )

    return Response({
        "parcelle": {
            "id": parcelle.id_parc,
            "code": parcelle.code_parc,
            "annee_mise_place": parcelle.annee_mise_place,
            "superficie_ha": (
                float(parcelle.superficie_ha)
                if parcelle.superficie_ha is not None else None
            ),
            "mode_faire_valoir": _suivre(parcelle, "id_mode", "lib_mode"),
            "date_georeferencement": _iso(georef.date_geor) if georef else None,
            "lng": parcelle.lng,
            "lat": parcelle.lat,
            "geometrie": json.loads(parcelle.geojson) if parcelle.geojson else None,
        },
        "localisation": {
            "district": _suivre(district, "lib_dist"),
            "region": _suivre(region, "lib_reg"),
            "departement": _suivre(departement, "lib_dept"),
            "sous_prefecture": _suivre(sous_pref, "lib_s_pref"),
            "localite": _suivre(localite, "lib_loc"),
            "quartier": _suivre(quartier, "lib_quar"),
        },
        "exploitant": {
            "id": exploitant.id_expl,
            "code": exploitant.code_expl,
            "nom": exploitant.nom_expl,
            "prenom": exploitant.pren_expl,
            "date_naissance": _iso(exploitant.date_nais),
            "lieu_naissance": exploitant.lieu_nais,
            "pays_naissance": exploitant.pays_nais,
            "situation_matrimoniale": exploitant.situa_mat,
            "profession": exploitant.profession,
            "nationalite": exploitant.nationalite,
            "contacts": exploitant.contacts,
            "niveau_instruction": _suivre(exploitant, "id_niv", "lib_niv"),
            "code_menage": _suivre(menage, "code_men"),
            "photo_url": _url_photo(exploitant.lien_photo),
        },
        "enqueteur": (
            {
                "id": enqueteur.id_enqt,
                "code": enqueteur.code_enqt,
                "nom_complet": enqueteur.nom_pren_enqt,
                "contact": enqueteur.cont_enqt,
            }
            if enqueteur else None
        ),
        "enquete": (
            {
                "date": _iso(enquete.date_enq),
                "numero_questionnaire": enquete.num_questionnaire,
            }
            if enquete else None
        ),
       
    })

# ── Recherche ──────────────────────────────────────────────────────

@api_view(["GET"])
def recherche_parcelles(request):
    """
    Cherche dans le code parcelle, le nom/prénom/code de l'exploitant et la localité.
    Chaque mot saisi doit se retrouver quelque part ("kouassi erick" fonctionne).
    Respecte les filtres reçus. 10 résultats au maximum.
    """
    terme = request.query_params.get("q", "").strip()
    if len(terme) < 2:
        return Response({"results": []})

    queryset = parcelles_filtrees(request.query_params).filter(geom_parc__isnull=False)
    for mot in terme.split()[:5]:
        queryset = queryset.filter(
            Q(code_parc__icontains=mot)
            | Q(id_expl__code_expl__icontains=mot)
            | Q(id_expl__nom_expl__icontains=mot)
            | Q(id_expl__pren_expl__icontains=mot)
            | Q(id_expl__id_men__id_quar__id_loc__lib_loc__icontains=mot)
        )

    lignes = (
        queryset
        .annotate(lng=CoordX("geom_parc"), lat=CoordY("geom_parc"))
        .values(
            "id_parc", "code_parc",
            "id_expl__nom_expl", "id_expl__pren_expl",
            "id_expl__id_men__id_quar__id_loc__lib_loc",
            "lng", "lat",
        )
        .order_by("code_parc")[:10]
    )

    return Response({
        "results": [
            {
                "id": l["id_parc"],
                "code": l["code_parc"],
                "nom": l["id_expl__nom_expl"],
                "prenom": l["id_expl__pren_expl"],
                "localite": l["id_expl__id_men__id_quar__id_loc__lib_loc"],
                "lng": l["lng"],
                "lat": l["lat"],
            }
            for l in lignes
        ]
    })

# ── Export ─────────────────────────────────────────────────────────

LIMITE_EXPORT_GEOJSON = 5000
CHEMIN_LOC = "id_expl__id_men__id_quar__id_loc"
CHEMIN_SP = f"{CHEMIN_LOC}__id_s_pref"

ENTETES_CSV = [
    "Code parcelle", "Superficie (ha)", "Année de mise en place",
    "Code exploitant", "Nom", "Prénom", "Téléphone exploitant",
    "Enquêteur", "Téléphone enquêteur",
    "Région", "Département", "Sous-préfecture", "Localité", "Quartier",
]

CHAMPS_CSV = [
    "code_parc", "superficie_ha", "annee_mise_place",
    "id_expl__code_expl", "id_expl__nom_expl", "id_expl__pren_expl", "id_expl__contacts",
    "id_enqt__nom_pren_enqt", "id_enqt__cont_enqt",
    f"{CHEMIN_SP}__id_dept__id_reg__lib_reg",
    f"{CHEMIN_SP}__id_dept__lib_dept",
    f"{CHEMIN_SP}__lib_s_pref",
    f"{CHEMIN_LOC}__lib_loc",
    "id_expl__id_men__id_quar__lib_quar",
]


class _Echo:
    """Pseudo-fichier : csv.writer y 'écrit' et récupère la ligne formatée."""
    def write(self, valeur):
        return valeur


def _cellule(valeur):
    """Texte propre pour Excel ; neutralise les débuts de formule (= + - @)."""
    if valeur is None:
        return ""
    texte = str(valeur)
    return "'" + texte if texte[:1] in ("=", "+", "-", "@") else texte


@require_GET
def export_parcelles(request):
    """
    Export des parcelles filtrées.
    ?fmt=csv (défaut) : toutes les parcelles, en flux.
    ?fmt=geojson     : 5 000 parcelles au maximum, avec géométrie.
    Note : le paramètre ne s'appelle pas `format`, réservé par Django REST framework.
    """
    fmt = request.GET.get("fmt", "csv")
    queryset = parcelles_filtrees(request.GET).order_by("id_parc")
    jour = date.today().isoformat()

    if fmt == "geojson":
        lignes = list(
            queryset.filter(geom_parc__isnull=False)
            .annotate(geojson=AsGeoJSON("geom_parc"))
            .values_list(
                "code_parc", "superficie_ha", "annee_mise_place",
                "id_expl__code_expl", "id_expl__nom_expl", "id_expl__pren_expl",
                "geojson",
            )[: LIMITE_EXPORT_GEOJSON + 1]
        )
        tronque = len(lignes) > LIMITE_EXPORT_GEOJSON
        features = [
            {
                "type": "Feature",
                "geometry": json.loads(geojson) if geojson else None,
                "properties": {
                    "code": code,
                    "superficie_ha": float(sup) if sup is not None else None,
                    "annee_mise_place": annee,
                    "code_exploitant": code_expl,
                    "nom": nom,
                    "prenom": prenom,
                },
            }
            for code, sup, annee, code_expl, nom, prenom, geojson
            in lignes[:LIMITE_EXPORT_GEOJSON]
        ]
        reponse = HttpResponse(
            json.dumps({"type": "FeatureCollection", "truncated": tronque, "features": features}),
            content_type="application/geo+json",
        )
        reponse["Content-Disposition"] = f'attachment; filename="parcelles_anacarde_{jour}.geojson"'
        return reponse

    # CSV : séparateur ; et BOM UTF-8 pour qu'Excel (français) lise bien les accents
    lignes = queryset.values_list(*CHAMPS_CSV).iterator(chunk_size=2000)

    def flux():
        ecrivain = csv.writer(_Echo(), delimiter=";")
        yield "\ufeff"
        yield ecrivain.writerow(ENTETES_CSV)
        for ligne in lignes:
            ligne = list(ligne)
            if ligne[1] is not None:
                ligne[1] = str(ligne[1]).replace(".", ",")   # superficie : virgule décimale
            yield ecrivain.writerow([_cellule(v) for v in ligne])

    reponse = StreamingHttpResponse(flux(), content_type="text/csv; charset=utf-8")
    reponse["Content-Disposition"] = f'attachment; filename="parcelles_anacarde_{jour}.csv"'
    return reponse


# ── Exploitants ────────────────────────────────────────────────────

CHEMIN_QUARTIER = "id_men__id_quar__lib_quar"


def exploitants_avec_parcelles():
    """Exploitants ayant au moins une parcelle validée, avec leurs totaux."""
    return (
        Exploitant.objects
        .annotate(nb_parcelles=Count("parcellecorrecte"))
        .filter(nb_parcelles__gt=0)
    )


CHEMINS_FILTRES_EXPLOITANT = {
    "region_id": "id_men__id_quar__id_loc__id_s_pref__id_dept__id_reg__id_reg",
    "departement_id": "id_men__id_quar__id_loc__id_s_pref__id_dept__id_dept",
    "sous_prefecture_id": "id_men__id_quar__id_loc__id_s_pref__id_s_pref",
    "localite_id": "id_men__id_quar__id_loc__id_loc",
}

def exploitants_filtres(params):
    """Exploitants (avec parcelles validées) selon la recherche `q` et les filtres géographiques."""
    queryset = exploitants_avec_parcelles()

    terme = params.get("q", "").strip()
    for mot in terme.split()[:5]:
        queryset = queryset.filter(
            Q(nom_expl__icontains=mot)
            | Q(pren_expl__icontains=mot)
            | Q(code_expl__icontains=mot)
            | Q(contacts__icontains=mot)
            | Q(**{f"{CHEMIN_QUARTIER}__icontains": mot})
        )

    for parametre, chemin in CHEMINS_FILTRES_EXPLOITANT.items():
        valeurs = liste_valeurs(params, parametre)
        if valeurs:
            queryset = queryset.filter(**{f"{chemin}__in": valeurs})
    return queryset

@api_view(["GET"])
def liste_exploitants_api(request):
    """
    Liste paginée des exploitants (avec parcelles validées).
    Paramètres : q (recherche), page, page_size.
    """
    queryset = exploitants_filtres(request.query_params)

    queryset = queryset.select_related("id_men__id_quar").order_by(
        "nom_expl", "pren_expl", "id_expl"
    )

    pagination = ExploitantPagination()
    page = pagination.paginate_queryset(queryset, request)

    resultat = [
        {
            "id": e.id_expl,
            "code": e.code_expl,
            "nom": e.nom_expl,
            "prenom": e.pren_expl,
            "contacts": e.contacts,
            "quartier": (
                e.id_men.id_quar.lib_quar
                if e.id_men and e.id_men.id_quar else None
            ),
            "nb_parcelles": e.nb_parcelles,
        }
        for e in page
    ]
    return pagination.get_paginated_response(resultat)

# ── Fiche exploitant ───────────────────────────────────────────────

@api_view(["GET"])
def fiche_exploitant(request, id_expl):
    """Identité d'un exploitant, indicateurs et liste de ses parcelles validées."""
    exploitant = get_object_or_404(
        Exploitant.objects.select_related(
            "id_niv",
            "id_men__id_quar__id_loc__id_s_pref__id_dept__id_reg__id_dist",
            "id_men__id_quar__id_loc__id_zone_denombrement",
        ),
        id_expl=id_expl,
    )

    parcelles = list(
        avec_superficie(ParcelleCorrecte.objects.filter(id_expl=exploitant.id_expl))
        .select_related("id_mode", "id_enqt")
        .annotate(
            lng=CoordX("geom_parc"),
            lat=CoordY("geom_parc"),
            geojson=GeoJSONSimplifie("geom_parc"),
        )
        .order_by("code_parc")
    )

    ids_parcelles = [p.id_parc for p in parcelles]

    infos = {}
    for inf in ParcelleInfo.objects.filter(
        code_parcel__in=[p.code_parc for p in parcelles]
    ).order_by("id_parcel"):
        infos[inf.code_parcel] = inf          # en cas de doublon, la ligne la plus récente gagne

    dates_georeferencement = {}
    for g in (
        Georeferencement.objects
        .filter(id_parc__in=ids_parcelles)
        .order_by("id_parc", "-date_geor")
        .values("id_parc", "date_geor")
    ):
        dates_georeferencement.setdefault(g["id_parc"], g["date_geor"])

    menage = exploitant.id_men
    quartier = _suivre(menage, "id_quar")
    localite = _suivre(quartier, "id_loc")
    sous_pref = _suivre(localite, "id_s_pref")
    departement = _suivre(sous_pref, "id_dept")
    region = _suivre(departement, "id_reg")

    # Localisation propre à chaque parcelle : une requête pour toutes
    lieux = {
        l["id_parc"]: l
        for l in (
            ParcelleCorrecte.objects.filter(id_expl=exploitant.id_expl)
            .values(
                "id_parc",
                "id_expl__id_men__id_quar__id_loc__id_s_pref__lib_s_pref",
                "id_expl__id_men__id_quar__id_loc__id_s_pref__id_dept__lib_dept",
                "id_expl__id_men__id_quar__id_loc__id_s_pref__id_dept__id_reg__lib_reg",
            )
        )
    }
    cle_sp = "id_expl__id_men__id_quar__id_loc__id_s_pref__lib_s_pref"
    cle_dept = "id_expl__id_men__id_quar__id_loc__id_s_pref__id_dept__lib_dept"
    cle_reg = "id_expl__id_men__id_quar__id_loc__id_s_pref__id_dept__id_reg__lib_reg"

    liste = []
    for p in parcelles:
        lieu = lieux.get(p.id_parc, {})

        enqueteur = _suivre(p, "id_enqt")

        liste.append({
            "id": p.id_parc,
            "code": p.code_parc,
            "superficie_ha": (
                float(p.superficie_ha)
                if p.superficie_ha is not None
                else None
            ),
            "annee_mise_place": p.annee_mise_place,
            "mode_faire_valoir": _suivre(p, "id_mode", "lib_mode"),
            "region": lieu.get(cle_reg),
            "departement": lieu.get(cle_dept),
            "sous_prefecture": lieu.get(cle_sp),
            "lng": p.lng,
            "lat": p.lat,
            "geometrie": json.loads(p.geojson) if p.geojson else None,

            "enqueteur": {
                "code": _suivre(enqueteur, "code_enqt"),
                "nom": _suivre(enqueteur, "nom_pren_enqt"),
                "contact": _suivre(enqueteur, "cont_enqt"),
            } if enqueteur else None,

            "date_georeferencement": _iso(
                dates_georeferencement.get(p.id_parc)
            ),

            "details": _details_parcelle(p, infos.get(p.code_parc)),
        })

    superficie_totale = sum(p["superficie_ha"] or 0 for p in liste)
    sous_prefectures = sorted({p["sous_prefecture"] for p in liste if p["sous_prefecture"]})
    departements = sorted({p["departement"] for p in liste if p["departement"]})
    regions = sorted({p["region"] for p in liste if p["region"]})

    data = {
        "exploitant": {
            "id": exploitant.id_expl,
            "code": exploitant.code_expl,
            "nom": exploitant.nom_expl,
            "prenom": exploitant.pren_expl,
            "date_naissance": _iso(exploitant.date_nais),
            "lieu_naissance": exploitant.lieu_nais,
            "pays_naissance": exploitant.pays_nais,
            "nationalite": exploitant.nationalite,
            "situation_matrimoniale": exploitant.situa_mat,
            "profession": exploitant.profession,
            "niveau_instruction": _suivre(exploitant, "id_niv", "lib_niv"),
            "contacts": exploitant.contacts,
            "code_menage": _suivre(menage, "code_men"),
            "photo_url": _url_photo(exploitant.lien_photo),
        },
        "residence": {
            "quartier": _suivre(quartier, "lib_quar"),
            "localite": _suivre(localite, "lib_loc"),
            "sous_prefecture": _suivre(sous_pref, "lib_s_pref"),
            "departement": _suivre(departement, "lib_dept"),
            "region": _suivre(region, "lib_reg"),
        },
        "menage": {
            "nom_chef": _suivre(menage, "nom_chef"),
            "prenom_chef": _suivre(menage, "pren_chef"),
            "contact_chef": _suivre(menage, "cont_chef"),
            "nb_enfants": _suivre(menage, "nb_enfant"),
            "nb_femmes": _suivre(menage, "nb_femme"),
        },
        "indicateurs": {
            "nb_parcelles": len(liste),
            "nb_localisees": sum(1 for p in liste if p["geometrie"]),
            "superficie_totale_ha": round(superficie_totale, 2),
            "regions": regions,
            "departements": departements,
            "sous_prefectures": sous_prefectures,
        },
        "parcelles": liste,
    }

    e = exploitant
    district = _suivre(region, "id_dist")
    denomb = (
        Denombrement.objects.filter(id_men=menage.id_men)
        .select_related("id_milieu_residence").order_by("-id_denomb").first()
    ) if menage else None

    data["exploitant"].update({
        "sexe": e.sexe,
        "formation_agricole": e.formation_agricole,
        "justificatif_identite": e.justificatif_identite,
        "numero_justificatif": e.numero_justicatif,
        "nb_justificatifs": e.nb_justificatif_identite,
        "beneficie_cmu": e.benificie_cmu,
        "numero_securite_sociale": e.numero_securite_social,
        "compte_mobile": e.compte_mobile,
        "photo_cmu": e.photo_cmu,
        "photo_chemin": e.lien_photo,
    })

    data["residence"].update({
        "district": _suivre(district, "lib_dist"),
        "zone": _suivre(localite, "id_zone_denombrement", "code_zone"),
        "milieu": _suivre(denomb, "id_milieu_residence", "lib_mil"),
    })

    data["menage"].update({
        "code": _suivre(menage, "code_men"),
        "nb_personnes": _suivre(menage, "nb_personne_menage"),
        "nb_en_charge": _suivre(menage, "nb_personne_en_charge"),
        "nb_scolarises": _suivre(menage, "nb_enfant_scolarise"),
        "a_exploitant": _suivre(menage, "a_exploitant_anarcade"),
        "nb_exploitants_reel": (
            Exploitant.objects.filter(id_men=menage.id_men).count() if menage else None
        ),
        "distance_sante": _suivre(menage, "distance_infr_sante"),
        "distance_ecole": _suivre(menage, "distance_etabl_scol"),
    })

    data["habitat"] = {
        "type_batiment": _suivre(menage, "type_batiment"),
        "murs": _suivre(menage, "materiaux_principal_murs"),
        "toit": _suivre(menage, "materiaux_principal_toit"),
        "sanitaire": _suivre(menage, "type_sanitaire"),
        "combustible": _suivre(menage, "source_combustible"),
        "eclairage": _suivre(menage, "source_eclairage"),
        "eau": _suivre(menage, "source_eau"),
    }
    data["quartier_services"] = {
        "reseau": _suivre(quartier, "reseau_accessible"),
        "internet": _suivre(quartier, "acces_internet"),
        "infr_sante": _suivre(quartier, "infrastr_sante"),
        "banque": _suivre(quartier, "structure_bancaire"),
    }

    data["socio"] = {
        "compte_bancaire": e.a_compte_bancaire,
        "raison_absence_compte": e.raison_absence_compte_bancaire,
        "montant_mensuel": e.montant_mensuel_transaction,
        "montant_max": e.montant_max_transaction,
        "depense_sante": e.depense_sante,
        "mobile_money": e.a_deja_utilise_compte_mobile_money,
        "raison_absence_mobile_money": e.raison_absence_compte_mobile_money,
        "membre_organisation": e.appartient_a_organisation_producteur,
        "type_organisation": e.type_organisation,
        "specialisation": e.specialisation_organisation,
        "tontine": e.participe_a_tontine,
        "type_tontine": e.type_tontine,
        "montant_tontine": e.montant_tontine,
        "batiment_stockage": e.a_batiment_stockage,
        "capacite_stockage": e.capacite_stockage,
        "machine_agricole": e.a_machine_agricole,
        "machine_agricole_detail": e.machine_agricole,
        "sechage": e.equipement_sechage,
        "brouettes": e.nb_brouette, "machettes": e.nb_machette,
        "atomisateurs": e.nb_atomisateur, "balances": e.nb_bascule,
        "tronconneuses": e.nb_tronconneuse, "automobiles": e.nb_atomobile,
        "motocyclettes": e.nb_motocyclette, "tricycles": e.nb_tricycle,
        "animaux_trait": e.nb_animaux_trait, "charrettes": e.nb_charette,
        "bicyclettes": e.nb_bicyclette, "autres_materiels": e.nb_autre_materiel,
    }

    data["pieces"] = [
        {
            "type": p.type_piece, "numero": p.numero_piece,
            "photos": [u for u in (_url_photo(c) for c in _chemins_photos(p.chemin_photo)) if u],
            "date": p.date_enregistrement.isoformat() if p.date_enregistrement else None,
        }
        for p in PieceJustificatif.objects.filter(id_expl=e.id_expl).order_by("-date_enregistrement")
    ]
    data["exploitant"]["photo_cmu_url"] = _url_photo(e.photo_cmu)
    return Response(data)





# ── Données : synthèse ─────────────────────────────────────────────

def _vide(champ):
    """Valeur absente : NULL ou texte vide."""
    return Q(**{f"{champ}__isnull": True}) | Q(**{champ: ""})


@api_view(["GET"])
def donnees_synthese(request):
    """Indicateurs clés et fiabilité des données, pour les filtres reçus."""
    parcelles = parcelles_filtrees(request.query_params)

    p = parcelles.aggregate(
        parcelles=Count("id_parc"),
        exploitants=Count("id_expl", distinct=True),
        hectares=Sum("superficie_ha"),
        moyenne=Avg("superficie_ha"),
        sans_superficie=Count("id_parc", filter=Q(superficie_ha__isnull=True)),
        sans_enqueteur=Count("id_parc", filter=Q(id_enqt__isnull=True)),
        sans_geometrie=Count("id_parc", filter=Q(geom_parc__isnull=True)),
    )

    exploitants = Exploitant.objects.filter(id_expl__in=parcelles.values("id_expl"))
    e = exploitants.aggregate(
        total=Count("id_expl"),
        sans_contact=Count("id_expl", filter=_vide("contacts")),
        sans_nom=Count("id_expl", filter=_vide("nom_expl")),
        sans_menage=Count("id_expl", filter=Q(id_men__isnull=True)),
    )

    # Taux de validation : global (la table des parcelles rejetées n'a pas de localisation)
    correctes = ParcelleCorrecte.objects.count()
    incorrectes = ParcelleIncorrecte.objects.count()

    def taux(n, total):
        return round(100 * n / total, 1) if total else 0

    return Response({
        "indicateurs": {
            "parcelles": p["parcelles"],
            "exploitants": p["exploitants"],
            "hectares": round(float(p["hectares"] or 0), 2),
            "superficie_moyenne": round(float(p["moyenne"] or 0), 2),
        },
        "qualite": {
            "parcelles": p["parcelles"],
            "sans_superficie": p["sans_superficie"],
            "sans_enqueteur": p["sans_enqueteur"],
            "sans_geometrie": p["sans_geometrie"],
            "exploitants": e["total"],
            "sans_contact": e["sans_contact"],
            "sans_nom": e["sans_nom"],
            "sans_menage": e["sans_menage"],
        },
        "validation": {
            "correctes": correctes,
            "incorrectes": incorrectes,
            "taux": taux(correctes, correctes + incorrectes),
        },
    })

# ── Données : répartition géographique ─────────────────────────────

# niveau affiché → (champ identifiant, champ nom, libellé)
NIVEAUX_REPARTITION = {
    "region": (
        f"{CHEMIN_SP}__id_dept__id_reg__id_reg",
        f"{CHEMIN_SP}__id_dept__id_reg__lib_reg",
        "Région",
    ),
    "departement": (
        f"{CHEMIN_SP}__id_dept__id_dept",
        f"{CHEMIN_SP}__id_dept__lib_dept",
        "Département",
    ),
    "sous_prefecture": (
        f"{CHEMIN_SP}__id_s_pref",
        f"{CHEMIN_SP}__lib_s_pref",
        "Sous-préfecture",
    ),
    "localite": (
        f"{CHEMIN_LOC}__id_loc",
        f"{CHEMIN_LOC}__lib_loc",
        "Localité",
    ),
}


@api_view(["GET"])
def donnees_repartition(request):
    """
    Parcelles, exploitants et hectares par zone.
    Le niveau s'adapte aux filtres : sans région on groupe par région,
    avec une région par département, etc.
    """
    p = request.query_params
    if not p.get("region_id"):
        niveau = "region"
    elif not p.get("departement_id"):
        niveau = "departement"
    elif not p.get("sous_prefecture_id"):
        niveau = "sous_prefecture"
    else:
        niveau = "localite"

    champ_id, champ_nom, libelle = NIVEAUX_REPARTITION[niveau]

    lignes = (
        parcelles_filtrees(p)
        .order_by()
        .values(champ_id, champ_nom)
        .annotate(
            parcelles=Count("id_parc"),
            exploitants=Count("id_expl", distinct=True),
            hectares=Sum("superficie_ha"),
        )
        .order_by("-parcelles")
    )

    return Response({
        "niveau": niveau,
        "libelle": libelle,
        "rows": [
            {
                "id": l[champ_id],
                "nom": l[champ_nom],
                "parcelles": l["parcelles"],
                "exploitants": l["exploitants"],
                "hectares": round(float(l["hectares"] or 0), 2),
            }
            for l in lignes
        ],
    })

# ── Données : structure des exploitations ──────────────────────────

ANNEE_MIN_VALIDE = 1950

CLASSES_SUPERFICIE = [
    ("Moins de 1 ha", None, 1),
    ("1 à 3 ha", 1, 3),
    ("3 à 5 ha", 3, 5),
    ("5 à 10 ha", 5, 10),
    ("Plus de 10 ha", 10, None),
]


def _borne(lo, hi):
    q = Q(superficie_ha__isnull=False)
    if lo is not None:
        q &= Q(superficie_ha__gte=lo)
    if hi is not None:
        q &= Q(superficie_ha__lt=hi)
    return q


@api_view(["GET"])
def donnees_structure(request):
    parcelles = parcelles_filtrees(request.query_params)
    annee = date.today().year

    # Années plausibles uniquement : les valeurs aberrantes sont ignorées
    valide = Q(annee_mise_place__gte=ANNEE_MIN_VALIDE, annee_mise_place__lte=annee)
    ages = [
        ("Moins de 5 ans", valide & Q(annee_mise_place__gt=annee - 5)),
        ("5 à 15 ans", valide & Q(annee_mise_place__lte=annee - 5, annee_mise_place__gt=annee - 15)),
        ("15 à 30 ans", valide & Q(annee_mise_place__lte=annee - 15, annee_mise_place__gt=annee - 30)),
        ("Plus de 30 ans", valide & Q(annee_mise_place__lte=annee - 30)),
    ]

    agg = {f"s{i}": Count("id_parc", filter=_borne(lo, hi))
           for i, (_, lo, hi) in enumerate(CLASSES_SUPERFICIE)}
    agg.update({f"a{i}": Count("id_parc", filter=q) for i, (_, q) in enumerate(ages)})
    r = parcelles.aggregate(**agg)

    # Nombre de parcelles par exploitant
    par_exploitant = Counter(
        parcelles.order_by().values("id_expl").annotate(n=Count("id_parc")).values_list("n", flat=True)
    )
    exploitants = [
        {"label": str(n) if n < 5 else "5 et plus",
         "exploitants": sum(c for k, c in par_exploitant.items() if (k == n if n < 5 else k >= 5))}
        for n in range(1, 6)
    ]

    foncier = (
        parcelles.order_by()
        .values("id_mode__lib_mode")
        .annotate(parcelles=Count("id_parc"), hectares=Sum("superficie_ha"))
        .order_by("-parcelles")
    )

    return Response({
        "superficie": [
            {"label": lib, "parcelles": r[f"s{i}"]}
            for i, (lib, _, _) in enumerate(CLASSES_SUPERFICIE)
        ],
        "parcelles_par_exploitant": exploitants,
        "age_vergers": [
            {"label": lib, "parcelles": r[f"a{i}"]} for i, (lib, _) in enumerate(ages)
        ],
        "foncier": [
            {
                "label": f["id_mode__lib_mode"] or "Non renseigné",
                "parcelles": f["parcelles"],
                "hectares": round(float(f["hectares"] or 0), 2),
            }
            for f in foncier
        ],
    })
# ── Données : profil des exploitants ───────────────────────────────

TRANCHES_AGE = [
    ("Moins de 30 ans", 15, 29),
    ("30 à 44 ans", 30, 44),
    ("45 à 59 ans", 45, 59),
    ("60 ans et plus", 60, 110),
]
ENFANTS_MAX = 25


def _repartition_champ(queryset, champ):
    lignes = (
        queryset.order_by()
        .values(champ)
        .annotate(n=Count("id_expl"))
        .order_by("-n")
    )
    return [{"label": l[champ] or "Non renseigné", "exploitants": l["n"]} for l in lignes]



@api_view(["GET"])
def donnees_profil(request):
    parcelles = parcelles_filtrees(request.query_params)
    exploitants = Exploitant.objects.filter(id_expl__in=parcelles.values("id_expl"))

    # Âge : dates plausibles uniquement
    aujourdhui = date.today()

    def naissance(age):
        try:
            return aujourdhui.replace(year=aujourdhui.year - age)
        except ValueError:  # 29 février
            return aujourdhui.replace(year=aujourdhui.year - age, day=28)

    agg = {}
    for i, (_, mini, maxi) in enumerate(TRANCHES_AGE):
        agg[f"t{i}"] = Count(
            "id_expl",
            filter=Q(
                date_nais__lte=naissance(mini),
                date_nais__gt=naissance(maxi + 1),
                date_nais__gte=date(1900, 1, 1),
            ),
        )
    ages = exploitants.aggregate(**agg)

    # Taille du ménage : texte → entier, valeurs invalides ignorées
    menages = (
        exploitants
        .filter(id_men__nb_enfant__regex=r"^[0-9]{1,2}$")
        .annotate(enfants=Cast("id_men__nb_enfant", IntegerField()))
        .filter(enfants__lte=ENFANTS_MAX)
    )
    par_enfants = Counter(menages.values_list("enfants", flat=True))
    enfants = [{"label": str(n), "exploitants": c} for n, c in sorted(par_enfants.items())]
    total_menages = sum(par_enfants.values())
    moyenne = (
        round(sum(n * c for n, c in par_enfants.items()) / total_menages, 1)
        if total_menages else None
    )

    return Response({
        "age": [
            {"label": lib, "exploitants": ages[f"t{i}"]}
            for i, (lib, _, _) in enumerate(TRANCHES_AGE)
        ],
        "instruction": _repartition_champ(exploitants, "id_niv__lib_niv"),
        "situation": _repartition_champ(exploitants, "situa_mat"),
        "enfants": enfants,
        "enfants_moyenne": moyenne,
    })

# ── Données : suivi des enquêtes ───────────────────────────────────

ENQUETE_DATE_MIN = date(2010, 1, 1)
LIMITE_ENQUETEURS = 50


def _mois_suivant(d):
    return date(d.year + (d.month == 12), d.month % 12 + 1, 1)


@api_view(["GET"])
def donnees_enquetes(request):
    parcelles = parcelles_filtrees(request.query_params)
    # Superficie totale de toutes les parcelles correspondant aux filtres
    total_hectares = parcelles.aggregate(
                total=Sum("superficie_ha")
            )["total"] or 0

    nom_q = request.query_params.get("enq_nom", "").strip()
    tel_q = re.sub(r"\D", "", request.query_params.get("enq_tel", ""))
    if tel_q.startswith("225") and len(tel_q) > 8:
        tel_q = tel_q[3:]
    recherche = bool(nom_q or tel_q)

    aujourdhui = date.today()

    # Enquêtes menées auprès des exploitants de la zone (dates plausibles uniquement)
    enquetes = Enquete.objects.filter(
        id_expl__in=parcelles.values("id_expl"),
        date_enq__gte=ENQUETE_DATE_MIN,
        date_enq__lte=aujourdhui,
    )

    comptes = {
        l["mois"]: l["n"]
        for l in enquetes.order_by()
        .annotate(mois=TruncMonth("date_enq"))
        .values("mois")
        .annotate(n=Count("id_enq"))
    }
    par_mois = []
    if comptes:
        mois, fin = min(comptes), max(comptes)
        while mois <= fin:
            par_mois.append({"mois": mois.strftime("%Y-%m"), "enquetes": comptes.get(mois, 0)})
            mois = _mois_suivant(mois)

    # Parcelles par enquêteur : le filtre s'applique à TOUS les enquêteurs avant la coupe
    avec_enqueteur = parcelles.filter(id_enqt__isnull=False).order_by()
    for mot in nom_q.split()[:5]:
        avec_enqueteur = avec_enqueteur.filter(id_enqt__nom_pren_enqt__icontains=mot)
    if tel_q:
        avec_enqueteur = avec_enqueteur.annotate(
            tel_propre=Replace(
                Replace(Replace(Replace("id_enqt__cont_enqt", Value(" "), Value("")),
                                Value("."), Value("")), Value("+"), Value("")), Value("-"), Value(""))
        ).filter(tel_propre__contains=tel_q)

    lignes = list(
        avec_enqueteur
        .values("id_enqt", "id_enqt__nom_pren_enqt", "id_enqt__code_enqt", "id_enqt__cont_enqt")
        .annotate(
            parcelles=Count("id_parc"),
            exploitants=Count("id_expl", distinct=True),
            hectares=Sum("superficie_ha"),
        )
        .order_by("-parcelles")
    )
    total_parcelles = sum(l["parcelles"] for l in lignes)
    limite = 200 if recherche else LIMITE_ENQUETEURS

    return Response({
        "resume": {
            "enquetes": sum(comptes.values()),
            "enqueteurs": len(lignes),
            "parcelles_avec_enqueteur": total_parcelles,
           "hectares_total": round(float(total_hectares), 2),
        },
        "par_mois": par_mois,
        "enqueteurs": [
            {
                "id": l["id_enqt"],
                "nom": l["id_enqt__nom_pren_enqt"],
                "code": l["id_enqt__code_enqt"],
                "contact": l["id_enqt__cont_enqt"],
                "parcelles": l["parcelles"],
                "exploitants": l["exploitants"],
                "hectares": round(float(l["hectares"] or 0), 2),
            }
            for l in lignes[:limite]
        ],
    })

    # ── Données : tableau récapitulatif ────────────────────────────────

@api_view(["GET"])
def donnees_recapitulatif(request):
    p = request.query_params
    if not p.get("region_id"):
        niveau = "region"
    elif not p.get("departement_id"):
        niveau = "departement"
    elif not p.get("sous_prefecture_id"):
        niveau = "sous_prefecture"
    else:
        niveau = "localite"

    champ_id, champ_nom, libelle = NIVEAUX_REPARTITION[niveau]
    base = parcelles_filtrees(p)

    def mesures():
        return dict(
            parcelles=Count("id_parc"),
            exploitants=Count("id_expl", distinct=True),
            hectares=Sum("superficie_ha"),
            moyenne=Avg("superficie_ha"),
            sans_enqueteur=Count("id_parc", filter=Q(id_enqt__isnull=True)),
            sans_superficie=Count("id_parc", filter=Q(superficie_ha__isnull=True)),
            sans_contact=Count("id_expl", distinct=True, filter=_vide("id_expl__contacts")),
        )

    def mise_en_forme(m):
        return {
            "parcelles": m["parcelles"],
            "exploitants": m["exploitants"],
            "hectares": round(float(m["hectares"] or 0), 2),
            "moyenne": round(float(m["moyenne"] or 0), 2),
            "sans_enqueteur": m["sans_enqueteur"],
            "sans_superficie": m["sans_superficie"],
            "sans_contact": m["sans_contact"],
        }

    lignes = (
        base.order_by()
        .values(champ_id, champ_nom)
        .annotate(**mesures())
        .order_by("-parcelles")
    )

    return Response({
        "niveau": niveau,
        "libelle": libelle,
        "rows": [
            {"id": l[champ_id], "nom": l[champ_nom], **mise_en_forme(l)}
            for l in lignes
        ],
        "total": mise_en_forme(base.order_by().aggregate(**mesures())),
    })

# ── Export de la géométrie d'une parcelle ──────────────────────────

def _attributs_export(parcelle):
    """Attributs identiques dans les trois formats (noms ≤ 10 caractères pour le DBF)."""
    expl = parcelle.id_expl
    return {
        "code": parcelle.code_parc,
        "sup_ha": float(parcelle.superficie_ha) if parcelle.superficie_ha is not None else None,
        "annee": parcelle.annee_mise_place,
        "code_expl": expl.code_expl,
        "nom_expl": ((expl.nom_expl or "") + " " + (expl.pren_expl or "")).strip() or None,
    }


def _kml(geometrie, attrs):
    def anneau(coords):
        return " ".join(f"{x},{y},0" for x, y in coords)

    def polygone(rings):
        exterieur = anneau(rings[0])
        trous = "".join(
            f"<innerBoundaryIs><LinearRing><coordinates>{anneau(r)}</coordinates></LinearRing></innerBoundaryIs>"
            for r in rings[1:]
        )
        return (
            "<Polygon><outerBoundaryIs><LinearRing>"
            f"<coordinates>{exterieur}</coordinates></LinearRing></outerBoundaryIs>{trous}</Polygon>"
        )

    polys = (
        [geometrie["coordinates"]] if geometrie["type"] == "Polygon" else geometrie["coordinates"]
    )
    corps = "".join(polygone(p) for p in polys)
    forme = corps if len(polys) == 1 else f"<MultiGeometry>{corps}</MultiGeometry>"

    donnees = "".join(
        f'<Data name="{k}"><value>{xml_escape(str(v))}</value></Data>'
        for k, v in attrs.items() if v is not None
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
        f"<name>{xml_escape(attrs['code'])}</name>"
        '<Style id="p"><LineStyle><color>ff452f14</color><width>2</width></LineStyle>'
        "<PolyStyle><color>664f9a4f</color></PolyStyle></Style>"
        f"<Placemark><name>{xml_escape(attrs['code'])}</name><styleUrl>#p</styleUrl>"
        f"<ExtendedData>{donnees}</ExtendedData>{forme}</Placemark>"
        "</Document></kml>"
    )


# def _shapefile_zip(geometrie, attrs):
    """Shapefile (WGS 84) zippé : .shp .shx .dbf .prj .cpg."""
    # from osgeo import ogr, osr

    srs = osr.SpatialReference()
    srs.ImportFromEPSG(4326)
    srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)  # x = longitude

    nom = "".join(c if c.isalnum() or c in "-_" else "_" for c in attrs["code"])

    with tempfile.TemporaryDirectory() as dossier:
        pilote = ogr.GetDriverByName("ESRI Shapefile")
        source = pilote.CreateDataSource(dossier)
        couche = source.CreateLayer(nom, srs, ogr.wkbMultiPolygon, ["ENCODING=UTF-8"])

        couche.CreateField(ogr.FieldDefn("code", ogr.OFTString))
        couche.CreateField(ogr.FieldDefn("sup_ha", ogr.OFTReal))
        couche.CreateField(ogr.FieldDefn("annee", ogr.OFTInteger))
        couche.CreateField(ogr.FieldDefn("code_expl", ogr.OFTString))
        couche.CreateField(ogr.FieldDefn("nom_expl", ogr.OFTString))

        objet = ogr.Feature(couche.GetLayerDefn())
        for cle, valeur in attrs.items():
            if valeur is not None:
                objet.SetField(cle, valeur)

        forme = ogr.CreateGeometryFromJson(json.dumps(geometrie))
        forme = ogr.ForceToMultiPolygon(forme)
        objet.SetGeometry(forme)
        couche.CreateFeature(objet)
        objet = None
        source = None  # écrit et ferme les fichiers

        tampon = io.BytesIO()
        with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
            for fichier in sorted(Path(dossier).iterdir()):
                z.write(fichier, fichier.name)
    return tampon.getvalue()

WKT_WGS84 = (
    'GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",'
    'SPHEROID["WGS_1984",6378137.0,298.257223563]],'
    'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]'
)


def _anneau_oriente(anneau, horaire):
    """Un shapefile exige : contour extérieur horaire, trous antihoraires."""
    aire = sum(
        (x2 - x1) * (y2 + y1)
        for (x1, y1), (x2, y2) in zip(anneau, anneau[1:])
    )
    # aire > 0 : sens horaire
    est_horaire = aire > 0
    return anneau if est_horaire == horaire else anneau[::-1]


def _shapefile_zip(geometrie, attrs):
    """Shapefile (WGS 84) zippé : .shp .shx .dbf .prj .cpg."""
    polys = (
        [geometrie["coordinates"]] if geometrie["type"] == "Polygon"
        else geometrie["coordinates"]
    )

    # Tous les anneaux de tous les polygones, bien orientés, dans une seule forme
    parties = []
    for rings in polys:
        for i, anneau in enumerate(rings):
            points = [(float(x), float(y)) for x, y, *_ in anneau]
            parties.append(_anneau_oriente(points, horaire=(i == 0)))

    nom = "".join(c if c.isalnum() or c in "-_" else "_" for c in attrs["code"])

    shp, shx, dbf = io.BytesIO(), io.BytesIO(), io.BytesIO()
    w = shapefile.Writer(shp=shp, shx=shx, dbf=dbf, shapeType=shapefile.POLYGON,
                         encoding="utf-8")
    w.field("code", "C", size=40)
    w.field("sup_ha", "N", size=16, decimal=6)
    w.field("annee", "N", size=6, decimal=0)
    w.field("code_expl", "C", size=40)
    w.field("nom_expl", "C", size=80)

    w.poly(parties)
    w.record(
        attrs["code"],
        attrs["sup_ha"],
        attrs["annee"],
        attrs["code_expl"],
        attrs["nom_expl"],
    )
    w.close()

    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{nom}.shp", shp.getvalue())
        z.writestr(f"{nom}.shx", shx.getvalue())
        z.writestr(f"{nom}.dbf", dbf.getvalue())
        z.writestr(f"{nom}.prj", WKT_WGS84)
        z.writestr(f"{nom}.cpg", "UTF-8")
    return tampon.getvalue()


@require_GET
def export_geometrie_parcelle(request, id_parc):
    """Géométrie exacte d'une parcelle : ?fmt=geojson | kml | shp."""
    fmt = request.GET.get("fmt", "geojson").lower()
    if fmt not in ("geojson", "kml", "shp"):
        return JsonResponse({"detail": "fmt attendu : geojson, kml ou shp"}, status=400)

    queryset = (
        avec_superficie(ParcelleCorrecte.objects)
        .select_related("id_expl")
        .annotate(geojson=AsGeoJSON("geom_parc"))
    )
    parcelle = get_object_or_404(queryset, id_parc=id_parc)
    if not parcelle.geojson:
        return JsonResponse({"detail": "Cette parcelle n'a pas de contour."}, status=404)

    geometrie = json.loads(parcelle.geojson)
    attrs = _attributs_export(parcelle)
    base = "".join(c if c.isalnum() or c in "-_" else "_" for c in parcelle.code_parc)

    if fmt == "geojson":
        contenu = json.dumps({
            "type": "FeatureCollection",
            "features": [{"type": "Feature", "geometry": geometrie, "properties": attrs}],
        })
        reponse = HttpResponse(contenu, content_type="application/geo+json")
        nom = f"{base}.geojson"
    elif fmt == "kml":
        reponse = HttpResponse(
            _kml(geometrie, attrs),
            content_type="application/vnd.google-earth.kml+xml",
        )
        nom = f"{base}.kml"
    else:
        try:
            contenu = _shapefile_zip(geometrie, attrs)
        except ImportError:
            return JsonResponse(
                {"detail": "GDAL n'est pas installé sur le serveur : export SHP indisponible."},
                status=501,
            )
        reponse = HttpResponse(_shapefile_zip(geometrie, attrs), content_type="application/zip")
        nom = f"{base}_shp.zip"

    reponse["Content-Disposition"] = f'attachment; filename="{nom}"'
    return reponse


# ------------------------- REGIONS ------------------------------------------------
@api_view(["GET"])
def liste_regions_geojson(request):
    regions = (
        Region.objects
        .filter(geom_reg__isnull=False)
        .annotate(geojson=AsGeoJSON("geom_reg"))
        .values("id_reg", "lib_reg", "geojson")
        .order_by("lib_reg")
    )

    features = []

    for region in regions:
        if not region["geojson"]:
            continue

        features.append({
            "type": "Feature",
            "geometry": json.loads(region["geojson"]),
            "properties": {
                "id_reg": region["id_reg"],
                "lib_reg": region["lib_reg"],
            },
        })

    return Response({
        "type": "FeatureCollection",
        "features": features,
    })




# ── Export complet des exploitants ─────────────────────────────────

M = "id_expl__id_men"   # ménage, depuis ParcelleCorrecte

# (en-tête, champ). Partie « exploitant » : répétée sur chaque ligne.
COLONNES_EXPLOITANT = [
    ("Code exploitant", "id_expl__code_expl"),
    ("Nom", "id_expl__nom_expl"),
    ("Prénom(s)", "id_expl__pren_expl"),
    ("Date de naissance", "id_expl__date_nais"),
    ("Lieu de naissance", "id_expl__lieu_nais"),
    ("Pays de naissance", "id_expl__pays_nais"),
    ("Nationalité", "id_expl__nationalite"),
    ("Situation matrimoniale", "id_expl__situa_mat"),
    ("Profession", "id_expl__profession"),
    ("Niveau d'instruction", "id_expl__id_niv__lib_niv"),
    ("Téléphone", "id_expl__contacts"),
    ("Nom (personne déclarée)", "id_expl__nom_declare"),
    ("Prénom(s) (personne déclarée)", "id_expl__pren_declare"),
    ("Contact (personne déclarée)", "id_expl__cont_declare"),
    ("Code ménage", f"{M}__code_men"),
    ("Nom du chef de ménage", f"{M}__nom_chef"),
    ("Prénom(s) du chef de ménage", f"{M}__pren_chef"),
    ("Contact du chef de ménage", f"{M}__cont_chef"),
    ("Nombre d'enfants", f"{M}__nb_enfant"),
    ("Nombre de femmes", f"{M}__nb_femme"),
    ("Région", f"{CHEMIN_SP}__id_dept__id_reg__lib_reg"),
    ("Département", f"{CHEMIN_SP}__id_dept__lib_dept"),
    ("Sous-préfecture", f"{CHEMIN_SP}__lib_s_pref"),
    ("Localité", f"{CHEMIN_LOC}__lib_loc"),
    ("Quartier", f"{M}__id_quar__lib_quar"),
]

COLONNES_PARCELLE = [
    ("Code parcelle", "code_parc"),
    ("Superficie (ha)", "superficie_ha"),
    ("Année de mise en place", "annee_mise_place"),
    ("Mode de faire-valoir", "id_mode__lib_mode"),
    ("Date de géoréférencement", "date_geor"),
    ("Enquêteur", "id_enqt__nom_pren_enqt"),
    ("Code enquêteur", "id_enqt__code_enqt"),
    ("Contact enquêteur", "id_enqt__cont_enqt"),
    ("Date de l'enquête", "date_enq"),
    ("N° de questionnaire", "num_quest"),
]

CHAMPS_EXPORT = [c for _, c in COLONNES_EXPLOITANT + COLONNES_PARCELLE]
N_EXPL = len(COLONNES_EXPLOITANT)
IDX_SUPERFICIE = N_EXPL + 1


def _valeur_csv(v):
    if v is None:
        return ""
    if isinstance(v, date):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, (Decimal, float)):
        return str(v).replace(".", ",")
    return _cellule(v)


def _valeur_xlsx(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, str):
        return ILLEGAL_CHARACTERS_RE.sub("", _cellule(v))
    return v


def _entete_xlsx(ws, titres):
    cellules = []
    for titre in titres:
        c = WriteOnlyCell(ws, value=titre)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F6B45")
        c.alignment = Alignment(vertical="center", wrap_text=True)
        cellules.append(c)
    ws.append(cellules)
    for i in range(1, len(titres) + 1):
        ws.column_dimensions[get_column_letter(i)].width = 20
    ws.freeze_panes = "A2"


def _libelles_filtres(params):
    """Filtres appliqués, en clair, pour la feuille « Informations »."""
    noms = {
        "region_id": ("region", "Région"),
        "departement_id": ("departement", "Département"),
        "sous_prefecture_id": ("sous_prefecture", "Sous-préfecture"),
        "localite_id": ("localite", "Localité"),
    }
    lignes = []
    for cle, (niveau, libelle) in noms.items():
        valeurs = liste_valeurs(params, cle)
        if not valeurs:
            continue
        modele, champ_id, champ_nom = MODELES_GEO[niveau]
        noms_zones = list(
            modele.objects.filter(**{f"{champ_id}__in": valeurs})
            .order_by(champ_nom).values_list(champ_nom, flat=True)
        )
        lignes.append((libelle, ", ".join(noms_zones) or ", ".join(valeurs)))
    if params.get("q", "").strip():
        lignes.append(("Recherche", params["q"].strip()))
    return lignes or [("Filtres", "Aucun (tous les exploitants)")]


@require_GET
def export_exploitants(request):
    """
    Export complet des exploitants filtrés : ?fmt=xlsx (défaut) | csv
    Accepte les mêmes paramètres que la liste : q, region_id, departement_id,
    sous_prefecture_id, localite_id.
    """
    fmt = request.GET.get("fmt", "xlsx").lower()
    if fmt not in ("csv", "xlsx"):
        return JsonResponse({"detail": "fmt attendu : xlsx ou csv"}, status=400)

    ids = exploitants_filtres(request.GET).order_by().values("id_expl")
    parcelles = (
        avec_superficie(ParcelleCorrecte.objects.filter(id_expl__in=ids))
        .annotate(
            date_geor=Subquery(
                Georeferencement.objects.filter(id_parc=OuterRef("id_parc"))
                .order_by("-date_geor").values("date_geor")[:1]
            ),
            date_enq=Subquery(
                Enquete.objects.filter(id_expl=OuterRef("id_expl"))
                .order_by("-date_enq").values("date_enq")[:1]
            ),
            num_quest=Subquery(
                Enquete.objects.filter(id_expl=OuterRef("id_expl"))
                .order_by("-date_enq").values("num_questionnaire")[:1]
            ),
        )
        .order_by("id_expl__nom_expl", "id_expl__pren_expl", "id_expl__id_expl", "code_parc")
        .values_list(*CHAMPS_EXPORT)
    )
    jour = date.today().isoformat()

    # ── CSV : tableau unique, une ligne par parcelle ──
    if fmt == "csv":
        def flux():
            ecrivain = csv.writer(_Echo(), delimiter=";")
            yield "\ufeff"
            yield ecrivain.writerow([t for t, _ in COLONNES_EXPLOITANT + COLONNES_PARCELLE])
            for ligne in parcelles.iterator(chunk_size=2000):
                yield ecrivain.writerow([_valeur_csv(v) for v in ligne])

        reponse = StreamingHttpResponse(flux(), content_type="text/csv; charset=utf-8")
        reponse["Content-Disposition"] = f'attachment; filename="exploitants_{jour}.csv"'
        return reponse

    # ── Excel : Informations / Exploitants / Parcelles ──
    lignes = list(parcelles.iterator(chunk_size=2000))

    exploitants = {}   # code exploitant → [valeurs, nb parcelles, superficie totale]
    for r in lignes:
        e = exploitants.setdefault(r[0], [list(r[:N_EXPL]), 0, 0.0])
        e[1] += 1
        e[2] += float(r[IDX_SUPERFICIE] or 0)

    wb = Workbook(write_only=True)

    info = wb.create_sheet("Informations")
    info.column_dimensions["A"].width = 26
    info.column_dimensions["B"].width = 50
    info.append(["Export des exploitants · Géoportail Anacarde"])
    info.append(["Date d'export", date.today().strftime("%d/%m/%Y")])
    for libelle, valeur in _libelles_filtres(request.GET):
        info.append([libelle, valeur])
    info.append(["Exploitants", len(exploitants)])
    info.append(["Parcelles", len(lignes)])
    info.append(["Superficie totale (ha)", round(sum(e[2] for e in exploitants.values()), 2)])

    ws_e = wb.create_sheet("Exploitants")
    titres_e = [t for t, _ in COLONNES_EXPLOITANT] + ["Nombre de parcelles", "Superficie totale (ha)"]
    _entete_xlsx(ws_e, titres_e)
    for valeurs, nb, sup in exploitants.values():
        ws_e.append([_valeur_xlsx(v) for v in valeurs] + [nb, round(sup, 2)])
    ws_e.auto_filter.ref = f"A1:{get_column_letter(len(titres_e))}{len(exploitants) + 1}"

    ws_p = wb.create_sheet("Parcelles")
    titres_p = ["Code exploitant", "Nom", "Prénom(s)"] + [t for t, _ in COLONNES_PARCELLE]
    _entete_xlsx(ws_p, titres_p)
    for r in lignes:
        ws_p.append([_valeur_xlsx(v) for v in (*r[:3], *r[N_EXPL:])])
    ws_p.auto_filter.ref = f"A1:{get_column_letter(len(titres_p))}{len(lignes) + 1}"

    tampon = io.BytesIO()
    wb.save(tampon)
    reponse = HttpResponse(
        tampon.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    reponse["Content-Disposition"] = f'attachment; filename="exploitants_{jour}.xlsx"'
    return reponse


# ── Import de parcelles validées ───────────────────────────────────

HA_MIN, HA_MAX = 0.01, 500
CHEVAUCHEMENT_MAX = 0.5
CODE_MAX = 50
LIMITE_LOT = 20000


def _jeton_ok(request):
    """Protection provisoire : si IMPORT_TOKEN est défini, l'en-tête X-Import-Token doit correspondre."""
    attendu = getattr(settings, "IMPORT_TOKEN", "")
    return not attendu or request.headers.get("X-Import-Token") == attendu


def _code_exploitant(code, props):
    for cle in ("code_exploitant", "code_expl"):
        v = props.get(cle)
        if v is not None and str(v).strip():
            return str(v).strip()
    return code[:-2] if code and len(code) > 2 else None


def _annee(props):
    for cle in ("annee_mise_place", "annee"):
        try:
            n = int(str(props.get(cle)).strip())
        except (TypeError, ValueError):
            continue
        if ANNEE_MIN_VALIDE <= n <= date.today().year:
            return n
    return None


def _analyser_geometrie(geojson_txt):
    """(valide_à_l_origine, géométrie corrigée en GeoJSON, superficie en ha). Lève une exception si illisible."""
    with transaction.atomic(), connection.cursor() as cur:   # savepoint : une erreur SQL ne casse pas le lot
        cur.execute(
            """
            WITH t AS (SELECT ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326) AS g),
                 v AS (SELECT ST_IsValid(g) AS ok,
                              ST_Multi(ST_CollectionExtract(ST_MakeValid(g), 3)) AS m FROM t)
            SELECT ok, ST_AsGeoJSON(m), ST_Area(m::geography) / 10000.0 FROM v
            """,
            [geojson_txt],
        )
        ok, corrige, ha = cur.fetchone()
    return ok, corrige, Decimal(str(ha or 0))


def _chevauche(geojson_txt, exclure_code=None):
    """Nombre de parcelles existantes recouvertes à plus de 50 % (0 si le calcul échoue)."""
    try:
        with transaction.atomic(), connection.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) FROM parcelle_correcte p,
                     (SELECT ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326) AS g) t
                WHERE p.geom_parc && t.g AND ST_Intersects(p.geom_parc, t.g)
                  AND (%s IS NULL OR p.code_parc <> %s)
                  AND ST_Area(ST_Intersection(p.geom_parc, t.g)::geography)
                      > %s * ST_Area(t.g::geography)
                """,
                [geojson_txt, exclure_code, exclure_code, float(param("chevauchement"))],
            )
            return cur.fetchone()[0]
    except Exception:
        return 0
    """Nombre de parcelles existantes recouvertes à plus de 50 % (0 si le calcul échoue)."""
    try:
        with transaction.atomic(), connection.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) FROM parcelle_correcte p,
                     (SELECT ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326) AS g) t
                WHERE p.geom_parc && t.g AND ST_Intersects(p.geom_parc, t.g)
                  AND ST_Area(ST_Intersection(p.geom_parc, t.g)::geography)
                      > %s * ST_Area(t.g::geography)
                """,
                [geojson_txt, CHEVAUCHEMENT_MAX],
            )
            return cur.fetchone()[0]
    except Exception:
        return 0


def _valider_lot(lot, items):
    prepares = []
    for i, item in enumerate(items):
        props = item.get("properties") if isinstance(item.get("properties"), dict) else {}
        code = str(item.get("code") or "").strip() or None
        prepares.append((i, code, props, item.get("geometry")))

    codes = [c for _, c, _, _ in prepares if c]
    vus = Counter(codes)
    en_base = set(ParcelleCorrecte.objects.filter(code_parc__in=codes).values_list("code_parc", flat=True))
    codes_expl = {_code_exploitant(c, p) for _, c, p, _ in prepares} - {None}
    expl = dict(Exploitant.objects.filter(code_expl__in=codes_expl).values_list("code_expl", "id_expl"))

    lignes, compte = [], Counter()
    for i, code, props, geom in prepares:
        msgs = []

        def erreur(t): msgs.append({"niveau": "erreur", "texte": t})
        def avert(t): msgs.append({"niveau": "avertissement", "texte": t})

        doublon = False
        if not code:
            erreur("Code de parcelle manquant.")
        elif len(code) > CODE_MAX:
            erreur(f"Code trop long (plus de {CODE_MAX} caractères).")
        elif vus[code] > 1:
            erreur("Code en double dans ce fichier.")
        elif code in en_base:
            doublon = True
            avert("Une parcelle portant ce code existe déjà : remplacement à confirmer à la publication.")

        id_expl = expl.get(_code_exploitant(code, props)) if code else None
        if code and id_expl is None:
            # Plus bloquant : l'exploitant sera créé à la publication Excel
            avert("Exploitant absent en base pour ce code (sera résolu via Excel).")

        geojson, ha = "", None
        if not isinstance(geom, dict) or geom.get("type") not in ("Polygon", "MultiPolygon"):
            erreur("Géométrie absente ou qui n'est pas un polygone.")
        else:
            try:
                ok, corrige, ha = _analyser_geometrie(json.dumps(geom))
                if not corrige or ha <= 0:
                    erreur("Géométrie vide ou impossible à réparer.")
                else:
                    geojson = corrige
                    if not ok:
                        avert("Géométrie invalide à l'origine : réparée automatiquement.")
                    if not (float(param("ha_min")) <= ha <= float(param("ha_max"))):
                        avert(f"Superficie inhabituelle ({ha:.2f} ha).")
                    if _chevauche(corrige, exclure_code=code if doublon else None):
                        avert("Chevauche une parcelle déjà enregistrée.")
            except Exception:
                erreur("Géométrie illisible.")

        statut = ("erreur" if any(m["niveau"] == "erreur" for m in msgs)
                  else "doublon" if doublon
                  else "avertissement" if msgs else "valide")
        compte[statut] += 1
        
        lignes.append(ImportParcelle(
            lot=lot, rang=i, code=code, geojson=geojson or json.dumps(geom or {}),
            proprietes=props, statut=statut, messages=msgs, id_expl=id_expl,uuid_parcelle=_extraire_uuid(props),
            superficie_ha=ha if geojson else None,
        ))

    ImportParcelle.objects.bulk_create(lignes, batch_size=500)
    lot.nb_total = len(lignes)
    lot.nb_valides = compte["valide"]
    lot.nb_avertissements = compte["avertissement"]
    lot.nb_erreurs = compte["erreur"]
    lot.nb_doublons = compte["doublon"]
    lot.save()


def _extraire_uuid(props: dict):
    if not isinstance(props, dict):
        return None
    for k in ("uuid", "UUID", "Uuid", "uuid_parcelle", "UUID_PARCELLE"):
        v = props.get(k)
        if v is not None and str(v).strip():
            return str(v).strip()
    # secours : clé contenant "uuid"
    for k, v in props.items():
        if "uuid" in str(k).lower() and v is not None and str(v).strip():
            return str(v).strip()
    return None

def _resume_lot(lot):
    return {
        "id": lot.id, "fichier": lot.nom_fichier, "format": lot.format, "statut": lot.statut,
        "cree_le": lot.cree_le.isoformat(),
        "publie_le": lot.publie_le.isoformat() if lot.publie_le else None,
        "total": lot.nb_total, "valides": lot.nb_valides,
        "avertissements": lot.nb_avertissements, "erreurs": lot.nb_erreurs,
        "doublons": lot.nb_doublons,
    }


@api_view(["GET", "POST"])
@permission_classes([droit_ecriture("importer")])  
def imports_collection(request):
    if request.method == "GET":
        return Response([_resume_lot(l) for l in ImportLot.objects.order_by("-cree_le")[:50]])

    # if not _jeton_ok(request):
    #     return Response({"detail": "Import non autorisé."}, status=403)
    items = request.data.get("items")
    if not isinstance(items, list) or not items:
        return Response({"detail": "Aucune parcelle à importer."}, status=400)
    if len(items) > LIMITE_LOT:
        return Response({"detail": f"Maximum {LIMITE_LOT} parcelles par fichier."}, status=400)

    with transaction.atomic():
        lot = ImportLot.objects.create(
            nom_fichier=str(request.data.get("fichier", "import"))[:255],
            format=str(request.data.get("format", ""))[:20],
        )
        _valider_lot(lot, items)

        # Journalisation
        journaliser(
            request,
            action="import_sig",
            cible=f"Lot SIG #{lot.id}",
            detail=f"Fichier « {lot.nom_fichier} » ({lot.format}) – {lot.nb_total} parcelle(s)",
        )
    return Response(_resume_lot(lot), status=201)


@api_view(["GET", "DELETE"])
@permission_classes([droit_ecriture("importer")])  
def import_detail(request, id_lot):
    lot = get_object_or_404(ImportLot, pk=id_lot)
    if request.method == "DELETE":
        # if not _jeton_ok(request):
        #     return Response({"detail": "Non autorisé."}, status=403)
        if lot.statut == "publie":
            return Response({"detail": "Annulez d'abord la publication."}, status=409)
        lot.delete()
        journaliser(request, "suppression_sig", f"Lot SIG #{lot.id}", lot.nom_fichier)
        return Response(status=204)
    return Response(_resume_lot(lot))


@api_view(["GET"])
@permission_classes([droit("voir_donnees_validees")])
def import_geojson(request, id_lot):
    lot = get_object_or_404(ImportLot, pk=id_lot)
    features = []

    # ---------- Après publication : uniquement parcelle_correcte ----------
    if lot.statut == "publie":
        # Parcelles publiées via la synchro de ce lot SIG
        matches = (
            SynchronisationMatch.objects
            .filter(lot_sig=lot, statut="publie", id_parc_publie__isnull=False)
            .select_related("import_parcelle")
        )
        ids_parc = [m.id_parc_publie for m in matches if m.id_parc_publie]

        # Secours : par UUID si id_parc_publie non renseigné
        uuids = [
            m.uuid for m in matches
            if m.uuid and not m.id_parc_publie
        ]

        qs = ParcelleCorrecte.objects.all()
        if ids_parc and uuids:
            qs = qs.filter(Q(id_parc__in=ids_parc) | Q(uuid_parcelle__in=uuids))
        elif ids_parc:
            qs = qs.filter(id_parc__in=ids_parc)
        elif uuids:
            qs = qs.filter(uuid_parcelle__in=uuids)
        else:
            qs = qs.none()

        for pc in qs.annotate(geojson=AsGeoJSON("geom_parc")):
            try:
                geometrie = json.loads(pc.geojson) if pc.geojson else None
            except (TypeError, json.JSONDecodeError):
                continue
            if not geometrie:
                continue

            features.append({
                "type": "Feature",
                "geometry": geometrie,
                "properties": {
                    "rang": pc.id_parc,
                    "code": pc.code_parc,
                    "cree_le":lot.cree_le,
                    "statut": "publiee",
                    "messages": [],
                    "superficie_ha": None,
                    "proprietes": {
                        "code": pc.code_parc,
                        "uuid_parcelle": pc.uuid_parcelle,
                    },
                },
            })

        return Response({"type": "FeatureCollection", "features": features})

    # ---------- Avant publication : tout le lot SIG (comportement actuel) ----------
    for p in lot.parcelles.all():
        try:
            geometrie = json.loads(p.geojson)
        except (TypeError, ValueError):
            continue
        if geometrie.get("type") not in ("Polygon", "MultiPolygon"):
            continue
        features.append({
            "type": "Feature",
            "geometry": geometrie,
            "properties": {
                "rang": p.rang,
                "code": p.code,
                "statut": p.statut,
                "messages": p.messages,
                "superficie_ha": float(p.superficie_ha) if p.superficie_ha is not None else None,
                "proprietes": p.proprietes,
            },
        })

    return Response({"type": "FeatureCollection", "features": features})

@api_view(["POST"])
@permission_classes([droit_ecriture("publier")])
def import_publier(request, id_lot):
    # if not _jeton_ok(request):
    #     return Response({"detail": "Non autorisé."}, status=403)
    lot = get_object_or_404(ImportLot, pk=id_lot)
    if lot.statut != "brouillon":
        return Response({"detail": "Ce lot n'est pas un brouillon."}, status=409)

    remplacer = request.data.get("remplacer", [])
    if not isinstance(remplacer, list) or not all(isinstance(r, int) for r in remplacer):
        return Response({"detail": "Liste « remplacer » invalide."}, status=400)
    confirmes = set(remplacer)

    bilan = Counter()
    with transaction.atomic(), connection.cursor() as cur:      # tout ou rien
        for p in lot.parcelles.exclude(statut="erreur").order_by("rang"):
            cur.execute(
                "SELECT id_parc, code_parc, annee_mise_place, superficie_tracee, id_expl, "
                "ST_AsGeoJSON(geom_parc) FROM parcelle_correcte WHERE code_parc = %s FOR UPDATE",
                [p.code],
            )
            existante = cur.fetchone()
            sup = f"{p.superficie_ha:.6f}".replace(".", ",") if p.superficie_ha is not None else None
            annee = _annee(p.proprietes)

            # Cas 1 : nouvelle parcelle → insertion
            if existante is None:
                cur.execute(
                    """
                    INSERT INTO parcelle_correcte
                        (code_parc, annee_mise_place, geom_parc, superficie_tracee, id_expl)
                    VALUES (%s, %s, ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326), %s, %s)
                    RETURNING id_parc
                    """,
                    [p.code, annee, p.geojson, sup, p.id_expl],
                )
                p.id_parc_publie = cur.fetchone()[0]
                p.statut = "publiee"
                p.save()
                bilan["inserees"] += 1
                continue

            id_existant = existante[0]

            # Cas 2b : doublon non confirmé → on garde l'ancienne, on rejette la nouvelle
            if p.rang not in confirmes:
                p.statut = "conservee"
                p.id_parc_remplace = id_existant
                p.messages = [*p.messages, {"niveau": "avertissement",
                              "texte": "Parcelle existante conservée : la nouvelle n'a pas été publiée."}]
                p.save()
                bilan["conservees"] += 1
                continue

            # Cas 2a : doublon confirmé → remplacement, id_parc conservé
            p.ancienne_version = {
                "annee_mise_place": existante[2],
                "superficie_tracee": existante[3],
                "id_expl": existante[4],
                "geometrie": existante[5],
            }
            cur.execute(
                """
                UPDATE parcelle_correcte
                   SET annee_mise_place = %s,
                       geom_parc = ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326),
                       superficie_tracee = %s,
                       id_expl = %s
                 WHERE id_parc = %s
                """,
                [annee, p.geojson, sup, p.id_expl, id_existant],
            )
            p.id_parc_publie = id_existant
            p.id_parc_remplace = id_existant
            p.statut = "remplacee"
            p.save()
            bilan["remplacees"] += 1

        if bilan["inserees"] + bilan["remplacees"] == 0:
            transaction.set_rollback(True)
            return Response({"detail": "Rien à publier : aucune insertion ni remplacement."}, status=409)

        lot.statut = "publie"
        lot.publie_le = timezone.now()
        lot.save()
        journaliser(request, "lot_publie", f"Lot #{lot.id}", lot.nom_fichier)

    return Response({**_resume_lot(lot), **bilan})

@api_view(["POST"])
@permission_classes([droit_ecriture("publier")])
def import_annuler(request, id_lot):
    # if not _jeton_ok(request):
    #     return Response({"detail": "Non autorisé."}, status=403)
    lot = get_object_or_404(ImportLot, pk=id_lot)
    if lot.statut != "publie":
        return Response({"detail": "Ce lot n'est pas publié."}, status=409)

    inserees = list(lot.parcelles.filter(statut="publiee").values_list("id_parc_publie", flat=True))
    remplacees = list(lot.parcelles.filter(statut="remplacee"))
    try:
        with transaction.atomic(), connection.cursor() as cur:
            for p in remplacees:
                v = p.ancienne_version or {}
                cur.execute(
                    """
                    UPDATE parcelle_correcte
                       SET annee_mise_place = %s,
                           geom_parc = ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326),
                           superficie_tracee = %s,
                           id_expl = %s
                     WHERE id_parc = %s
                    """,
                    [v.get("annee_mise_place"), v.get("geometrie"),
                     v.get("superficie_tracee"), v.get("id_expl"), p.id_parc_remplace],
                )
                p.statut, p.id_parc_publie = "doublon", None
                p.save()
            if inserees:
                cur.execute("DELETE FROM parcelle_correcte WHERE id_parc = ANY(%s)", [inserees])
            lot.parcelles.filter(statut="publiee").update(statut="valide", id_parc_publie=None)
            lot.parcelles.filter(statut="conservee").update(statut="doublon", id_parc_remplace=None)
            lot.statut = "annule"
            lot.save()
    except IntegrityError:
        return Response(
            {"detail": "Des données (géoréférencement, etc.) référencent déjà ces parcelles : annulation impossible."},
            status=409,
        )
    return Response(_resume_lot(lot))

@api_view(["GET"])
@permission_classes([droit("voir_donnees_validees")])
def import_apercu(request, id_lot):
    """Doublons du lot, avec la parcelle existante à côté de la nouvelle (pour confirmation)."""
    lot = get_object_or_404(ImportLot, pk=id_lot)
    if lot.statut != "brouillon":
        return Response({"detail": "Ce lot n'est pas un brouillon."}, status=409)

    doublons = list(lot.parcelles.filter(statut="doublon"))
    existants = {
        p["code_parc"]: p
        for p in avec_superficie(ParcelleCorrecte.objects.filter(code_parc__in=[d.code for d in doublons]))
        .values("id_parc", "code_parc", "annee_mise_place", "superficie_ha", "id_expl__code_expl")
    }
    return Response({
        "a_inserer": lot.parcelles.filter(statut__in=["valide", "avertissement"]).count(),
        "erreurs": lot.parcelles.filter(statut="erreur").count(),
        "doublons": [
            {
                "rang": d.rang,
                "code": d.code,
                "nouvelle": {
                    "superficie_ha": float(d.superficie_ha) if d.superficie_ha is not None else None,
                    "annee": _annee(d.proprietes),
                },
                "existante": (
                    {
                        "id": e["id_parc"],
                        "superficie_ha": float(e["superficie_ha"]) if e["superficie_ha"] is not None else None,
                        "annee": e["annee_mise_place"],
                        "code_exploitant": e["id_expl__code_expl"],
                    }
                    if (e := existants.get(d.code)) else None
                ),
            }
            for d in doublons
        ],
    })

# ── Dénombrements ──────────────────────────────────────────────────

CHEMIN_REGION_Q = "id_loc__id_s_pref__id_dept__id_reg"
OUI = r"^(oui|yes|true|1)$"
NON = r"^(non|no|false|0)$"

COLONNES_DENOMB = [
    ("id", "ID"), ("uuid", "UUID"), ("num_questionnaire", "N° questionnaire"),
    ("date_enquete", "Date enquête"),
    ("enqueteur_nom", "Enquêteur (nom et prénom)"), ("enqueteur_contact", "Contact enquêteur"),
    ("gps", "Coordonnées GPS"), ("district", "District"), ("region", "Région"),
    ("departement", "Département"), ("sous_prefecture", "Sous-préfecture"),
    ("secteur", "Secteur administratif"), ("zone", "Zone dénombrement"),
    ("localite", "Localité"), ("quartier", "Quartier / Campement"),
    ("milieu", "Milieu résidence"), ("code_menage", "Code ménage"),
    ("nb_exploitants", "Nb exploitants"), ("a_exploitant", "A exploitant"),
    ("nom_chef", "Nom chef ménage"), ("prenom_chef", "Prénom chef ménage"),
    ("contact_chef", "Contact chef ménage"),
    ("exploitant_present", "Exploitant présent ?"), ("est_representant", "Représentant ?"),
    ("nom_representant", "Nom représentant"), ("prenom_representant", "Prénom représentant"),
    ("contact_representant", "Contact représentant"),
    ("statut", "Statut"), ("source", "Source"), ("cree_le", "Créé le"),
]

# paramètre → chemin depuis Quartier jusqu'à l'identifiant du niveau
CHAMPS_GEO_DENOMB = {
    "region_id": "id_loc__id_s_pref__id_dept__id_reg__id_reg",
    "departement_id": "id_loc__id_s_pref__id_dept__id_dept",
    "sous_prefecture_id": "id_loc__id_s_pref__id_s_pref",
    "localite_id": "id_loc__id_loc",
}

def denombrements_filtres(params):
    qs = Denombrement.objects.all()

    for mot in params.get("q", "").strip().split()[:5]:
        qs = qs.filter(
            Q(nom_chef_menage__icontains=mot) | Q(prenom_chef_menage__icontains=mot)
            | Q(num_questionnaire__icontains=mot) | Q(uuid__icontains=mot)
            | Q(code_men__icontains=mot) | Q(id_men__code_men__icontains=mot)
            | Q(nom_prenom_enqt__icontains=mot)
            | Q(id_quar__lib_quar__icontains=mot) | Q(id_men__id_quar__lib_quar__icontains=mot)
            | Q(id_quar__id_loc__lib_loc__icontains=mot)
            | Q(id_men__id_quar__id_loc__lib_loc__icontains=mot)
        )

    # Filtres géographiques multiples (valeurs séparées par des virgules)
    for param, champ in CHAMPS_GEO_DENOMB.items():
        valeurs = liste_valeurs(params, param)
        if valeurs:
            qs = qs.filter(
                Q(**{f"id_quar__{champ}__in": valeurs})
                | Q(**{f"id_men__id_quar__{champ}__in": valeurs})
            )

    statut = (params.get("statut") or "").strip()
    if statut:
        qs = qs.filter(statut=statut)

    milieux = liste_valeurs(params, "milieu_id")
    if milieux:
        qs = qs.filter(id_milieu_residence__in=milieux)

    ids = liste_valeurs(params, "ids")[:50000]
    if ids:
        qs = qs.filter(id_denomb__in=ids)
    return qs


def avec_details_denomb(qs):
    """Charge la géographie et ajoute les infos tirées des exploitants du ménage."""
    geo = "id_loc__id_s_pref__id_dept__id_reg__id_dist"
    zone = "id_loc__id_zone_denombrement"
    tous = Exploitant.objects.filter(id_men=OuterRef("id_men")).order_by("id_expl")
    avec_repr = tous.exclude(nom_representant__isnull=True).exclude(nom_representant="")
    nb = (Exploitant.objects.filter(id_men=OuterRef("id_men")).order_by()
          .values("id_men").annotate(n=Count("id_expl")).values("n"))

    return qs.select_related(
        "id_milieu_residence", "id_men",
        f"id_quar__{geo}", f"id_quar__{zone}",
        f"id_men__id_quar__{geo}", f"id_men__id_quar__{zone}",
    ).annotate(
        nb_enregistres=Coalesce(Subquery(nb, output_field=IntegerField()), 0),
        est_repr=Coalesce(
            Subquery(avec_repr.values("exploitant_est_representant")[:1]),
            Subquery(tous.values("exploitant_est_representant")[:1]),
            output_field=CharField(),
        ),
        nom_repr=Subquery(avec_repr.values("nom_representant")[:1]),
        pren_repr=Subquery(avec_repr.values("prenom_representant")[:1]),
        cont_repr=Subquery(avec_repr.values("contact_representant")[:1]),
    )


def _ligne_denombrement(d):
    q = d.id_quar or _suivre(d.id_men, "id_quar")
    loc = _suivre(q, "id_loc")
    sp = _suivre(loc, "id_s_pref")
    dept = _suivre(sp, "id_dept")
    reg = _suivre(dept, "id_reg")
    return {
        "id": d.id_denomb,
        "uuid": d.uuid,
        "num_questionnaire": d.num_questionnaire,
        "date_enquete": d.date_enqt,
        "enqueteur_nom": d.nom_prenom_enqt,
        "enqueteur_contact": d.contact_enqt,
        "gps": d.coordonnee_gps,
        "district": _suivre(reg, "id_dist", "lib_dist"),
        "region": _suivre(reg, "lib_reg"),
        "departement": _suivre(dept, "lib_dept"),
        "sous_prefecture": _suivre(sp, "lib_s_pref"),
        "secteur": d.secteur_administratif,
        "zone": _suivre(loc, "id_zone_denombrement", "code_zone"),
        "localite": _suivre(loc, "lib_loc"),
        "quartier": _suivre(q, "lib_quar"),
        "milieu": _suivre(d.id_milieu_residence, "lib_mil"),
        "code_menage": d.code_men or _suivre(d.id_men, "code_men"),
        "nb_exploitants": d.nb_exploitant,
        "a_exploitant": d.a_exploitant,
        "nom_chef": d.nom_chef_menage,
        "prenom_chef": d.prenom_chef_menage,
        "contact_chef": d.contact_chef_menage,
        "exploitant_present": "Oui" if d.nb_enregistres > 0 else "Non",
        "est_representant": d.est_repr,
        "nom_representant": d.nom_repr,
        "prenom_representant": d.pren_repr,
        "contact_representant": d.cont_repr,
        "statut": d.statut,
        "source": d.source,
        "cree_le": d.date_creation,
    }


@api_view(["GET"])
def liste_denombrements(request):
    qs = avec_details_denomb(denombrements_filtres(request.query_params)).order_by("-id_denomb")
    pagination = DenombrementPagination()
    page = pagination.paginate_queryset(qs, request)
    return pagination.get_paginated_response([_ligne_denombrement(d) for d in page])


@api_view(["GET"])
def stats_denombrements(request):
    r = denombrements_filtres(request.query_params).aggregate(
        fiches=Count("id_denomb"),
        avec_exploitant=Count("id_denomb", filter=Q(a_exploitant__iregex=OUI)),
        sans_exploitant=Count("id_denomb", filter=Q(a_exploitant__iregex=NON)),
        validees=Count("id_denomb", filter=Q(statut__istartswith="valid")),
        exploitants=Sum(Case(
            When(nb_exploitant__regex=r"^[0-9]{1,3}$", then=Cast("nb_exploitant", IntegerField())),
            default=0, output_field=IntegerField(),
        )),
    )
    sans_exploitant=r["fiches"]-r["avec_exploitant"]
    return Response({
        "fiches": r["fiches"], "avec_exploitant": r["avec_exploitant"],"sans_exploitant":r["sans_exploitant"],
        "validees": r["validees"], "exploitants": r["exploitants"] or 0,
    })


@api_view(["GET"])
def filtres_denombrements(request):
    statuts = sorted(
        Denombrement.objects.exclude(statut__isnull=True).exclude(statut="")
        .order_by().values_list("statut", flat=True).distinct()
    )
    regions = (
        Region.objects.filter(
            Q(departement__sousprefecture__localite__quartier__denombrement__isnull=False)
            | Q(departement__sousprefecture__localite__quartier__menage__denombrement__isnull=False)
        ).distinct().order_by("lib_reg").values("id_reg", "lib_reg")
    )
    return Response({
        "statuts": statuts,
        "regions": list(regions),
        "milieux": list(MilieuResidence.objects.order_by("lib_mil").values("id_milieu", "lib_mil")),
    })


@csrf_exempt
@require_http_methods(["GET", "POST"])
def export_denombrements(request):
    """?fmt=xlsx (défaut) | csv. Filtres et `ids` (liste d'identifiants) en GET ou POST."""
    params = request.POST if request.method == "POST" else request.GET
    fmt = params.get("fmt", "xlsx").lower()
    if fmt not in ("xlsx", "csv"):
        return JsonResponse({"detail": "fmt attendu : xlsx ou csv"}, status=400)

    qs = avec_details_denomb(denombrements_filtres(params)).order_by("-id_denomb")
    titres = [t for _, t in COLONNES_DENOMB]
    cles = [k for k, _ in COLONNES_DENOMB]
    jour = date.today().isoformat()

    def valeurs(d):
        ligne = _ligne_denombrement(d)
        return [ligne[k] for k in cles]

    if fmt == "csv":
        def flux():
            ecrivain = csv.writer(_Echo(), delimiter=";")
            yield "\ufeff"
            yield ecrivain.writerow(titres)
            for d in qs.iterator(chunk_size=2000):
                yield ecrivain.writerow([_cellule(v) for v in valeurs(d)])
        rep = StreamingHttpResponse(flux(), content_type="text/csv; charset=utf-8")
        rep["Content-Disposition"] = f'attachment; filename="denombrements_{jour}.csv"'
        return rep

    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Dénombrements")
    _entete_xlsx(ws, titres)
    n = 0
    for d in qs.iterator(chunk_size=2000):
        ws.append([_valeur_xlsx(v) for v in valeurs(d)])
        n += 1
    ws.auto_filter.ref = f"A1:{get_column_letter(len(titres))}{n + 1}"
    tampon = io.BytesIO()
    wb.save(tampon)
    rep = HttpResponse(
        tampon.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    rep["Content-Disposition"] = f'attachment; filename="denombrements_{jour}.xlsx"'
    return rep


@api_view(["GET"])
def options_geo_denombrements(request, niveau):
    """Zones présentes dans les dénombrements, restreintes aux filtres déjà cochés."""
    modeles = {
        "regions": (Region, "id_reg", "lib_reg", "region_id"),
        "departements": (Departement, "id_dept", "lib_dept", "departement_id"),
        "sous-prefectures": (SousPrefecture, "id_s_pref", "lib_s_pref", "sous_prefecture_id"),
        "localites": (Localite, "id_loc", "lib_loc", "localite_id"),
    }
    if niveau not in modeles:
        return Response({"detail": "Niveau inconnu."}, status=400)
    modele, champ_id, champ_nom, param = modeles[niveau]

    # On ignore le filtre du niveau demandé : on veut toutes ses options possibles
    params = request.query_params.copy()
    for cle in ("q", "statut", "milieu_id", param):
        params.pop(cle, None)
    # Les niveaux inférieurs ne restreignent pas les niveaux supérieurs
    ordre = ["region_id", "departement_id", "sous_prefecture_id", "localite_id"]
    for cle in ordre[ordre.index(param):]:
        params.pop(cle, None)

    qs = denombrements_filtres(params)
    chemin = CHAMPS_GEO_DENOMB[param]
    ids = set(qs.values_list(f"id_quar__{chemin}", flat=True)) | set(
        qs.values_list(f"id_men__id_quar__{chemin}", flat=True)
    )
    ids.discard(None)
    objets = (modele.objects.filter(**{f"{champ_id}__in": ids})
              .order_by(champ_nom).values(champ_id, champ_nom))
    return Response([{"id": o[champ_id], "nom": o[champ_nom]} for o in objets])


# ── Ménages ────────────────────────────────────────────────────────

# paramètre → chemin depuis Menage jusqu'à l'identifiant du niveau
CHAMPS_GEO_MENAGE = {
    "region_id": "id_quar__id_loc__id_s_pref__id_dept__id_reg__id_reg",
    "departement_id": "id_quar__id_loc__id_s_pref__id_dept__id_dept",
    "sous_prefecture_id": "id_quar__id_loc__id_s_pref__id_s_pref",
    "zone_id": "id_quar__id_loc__id_zone_denombrement__id_zone",
    "localite_id": "id_quar__id_loc__id_loc",
}
ORDRE_GEO_MENAGE = list(CHAMPS_GEO_MENAGE)


def menages_filtres(params):
    qs = Menage.objects.all()

    # Recherche : code ménage, nom ou prénom d'un exploitant du ménage
    for mot in params.get("q", "").strip().split()[:5]:
        qs = qs.filter(
            Q(code_men__icontains=mot)
            | Q(id_men__in=Exploitant.objects.filter(
                Q(nom_expl__icontains=mot) | Q(pren_expl__icontains=mot)
            ).values("id_men"))
        )

    for param, chemin in CHAMPS_GEO_MENAGE.items():
        valeurs = liste_valeurs(params, param)
        if valeurs:
            qs = qs.filter(**{f"{chemin}__in": valeurs})

    ids = liste_valeurs(params, "ids")[:50000]
    if ids:
        qs = qs.filter(id_men__in=ids)
    return qs


def avec_details_menage(qs):
    nb = (Exploitant.objects.filter(id_men=OuterRef("id_men")).order_by()
          .values("id_men").annotate(n=Count("id_expl")).values("n"))
    geo = "id_loc__id_s_pref__id_dept__id_reg__id_dist"
    return qs.select_related(
        f"id_quar__{geo}", "id_quar__id_loc__id_zone_denombrement"
    ).annotate(nb_reel=Coalesce(Subquery(nb, output_field=IntegerField()), 0))


def _ligne_menage(m):
    q = m.id_quar
    loc = _suivre(q, "id_loc")
    sp = _suivre(loc, "id_s_pref")
    dept = _suivre(sp, "id_dept")
    reg = _suivre(dept, "id_reg")
    return {
        "id": m.id_men, "code_menage": m.code_men,
        "nom_chef": m.nom_chef, "prenom_chef": m.pren_chef, "contact_chef": m.cont_chef,
        "nb_enfants": m.nb_enfant, "nb_femmes": m.nb_femme,
        "nb_personne_en_charge": m.nb_personne_en_charge,
        "nb_personne_menage": m.nb_personne_menage,
        "nb_enfant_scolarise": m.nb_enfant_scolarise,
        "type_batiment": m.type_batiment,
        "materiaux_murs": m.materiaux_principal_murs,
        "materiaux_toit": m.materiaux_principal_toit,
        "type_sanitaire": m.type_sanitaire,
        "source_combustible": m.source_combustible,
        "source_eclairage": m.source_eclairage,
        "source_eau": m.source_eau,
        "nb_exploitant": m.nb_exploitant,
        "a_exploitant": m.a_exploitant_anarcade,
        "distance_sante": m.distance_infr_sante,
        "distance_ecole": m.distance_etabl_scol,
        "quartier": _suivre(q, "lib_quar"),
        "reseau": _suivre(q, "reseau_accessible"),
        "internet": _suivre(q, "acces_internet"),
        "infr_sante": _suivre(q, "infrastr_sante"),
        "banque": _suivre(q, "structure_bancaire"),
        "localite": _suivre(loc, "lib_loc"),
        "zone": _suivre(loc, "id_zone_denombrement", "code_zone"),
        "sous_prefecture": _suivre(sp, "lib_s_pref"),
        "departement": _suivre(dept, "lib_dept"),
        "region": _suivre(reg, "lib_reg"),
        "district": _suivre(reg, "id_dist", "lib_dist"),
        "nb_exploitants_reel": m.nb_reel,
    }


@api_view(["GET"])
def liste_menages(request):
    qs = avec_details_menage(menages_filtres(request.query_params)).order_by("code_men")
    pagination = MenagePagination()
    page = pagination.paginate_queryset(qs, request)
    return pagination.get_paginated_response([_ligne_menage(m) for m in page])


@api_view(["GET", "POST"])
def stats_menages(request):
    params = request.data if request.method == "POST" else request.query_params
    base = menages_filtres(params)
    total = base.count()

    #Exploitant réelement enregistré
    exploitants = Exploitant.objects.filter(id_men__in=base.values("id_men"))
    nb_exploitant = exploitants.count()
    avec = exploitants.order_by().values("id_men").distinct().count()
    # total = base.count()
    avec_plusieurs_exploitant=(
        exploitants
        .values("id_men")
        .annotate(nb=Count("id_expl"))
        .filter(nb__gt=2)
        .count()
        )
                    
    # avec = base.filter(
    #     exploitant__isnull=False          # si related_name par défaut
    # ).distinct().count()
    # ou plus explicite :
    # avec = base.filter(id_men__in=Exploitant.objects.values("id_men")).count()

    return Response({
        "total": total,
        "avec":total - avec_plusieurs_exploitant,
        "sans": total - avec,
        "exploitants":nb_exploitant,
        "avec_plusieurs":avec_plusieurs_exploitant
    })



@api_view(["GET"])
def options_geo_menages(request, niveau):
    """Zones présentes dans les ménages, restreintes aux niveaux déjà cochés au-dessus."""
    niveaux = {
        "regions": (Region, "id_reg", "lib_reg", "region_id"),
        "departements": (Departement, "id_dept", "lib_dept", "departement_id"),
        "sous-prefectures": (SousPrefecture, "id_s_pref", "lib_s_pref", "sous_prefecture_id"),
        "zones": (ZoneDenombrement, "id_zone", "code_zone", "zone_id"),
        "localites": (Localite, "id_loc", "lib_loc", "localite_id"),
    }
    if niveau not in niveaux:
        return Response({"detail": "Niveau inconnu."}, status=400)
    modele, champ_id, champ_nom, param = niveaux[niveau]

    params = request.query_params.copy()
    params.pop("q", None)
    for cle in ORDRE_GEO_MENAGE[ORDRE_GEO_MENAGE.index(param):]:
        params.pop(cle, None)

    ids = set(menages_filtres(params).values_list(CHAMPS_GEO_MENAGE[param], flat=True))
    ids.discard(None)
    objets = (modele.objects.filter(**{f"{champ_id}__in": ids})
              .order_by(champ_nom).values(champ_id, champ_nom))
    return Response([{"id": o[champ_id], "nom": o[champ_nom]} for o in objets])

COLONNES_MENAGE = [
    ("code_menage", "Code ménage"), ("nom_chef", "Nom chef"), ("prenom_chef", "Prénom chef"),
    ("contact_chef", "Contact chef"), ("nb_enfants", "Nb enfants"), ("nb_femmes", "Nb femmes"),
    ("nb_personne_en_charge", "Nb personne en charge"), ("nb_personne_menage", "Nb personne ménage"),
    ("nb_enfant_scolarise", "Nb enfant scolarisé"), ("type_batiment", "Type bâtiment"),
    ("materiaux_murs", "Matériaux murs"), ("materiaux_toit", "Matériaux toit"),
    ("type_sanitaire", "Type sanitaire"), ("source_combustible", "Source combustible"),
    ("source_eclairage", "Source éclairage"), ("source_eau", "Source eau"),
    ("nb_exploitant", "Nb exploitant"), ("a_exploitant", "A exploitant anacarde"),
    ("distance_sante", "Distance infr. santé"), ("distance_ecole", "Distance étab. scolaire"),
    ("quartier", "Quartier"), ("reseau", "Réseau accessible"), ("internet", "Accès internet"),
    ("infr_sante", "Infr. santé (quartier)"), ("banque", "Structure bancaire"),
    ("localite", "Localité"), ("zone", "Zone dénombrement"), ("sous_prefecture", "Sous-préfecture"),
    ("departement", "Département"), ("region", "Région"), ("district", "District"),
    ("nb_exploitants_reel", "Nb exploitants du ménage"),
]


@csrf_exempt
@require_http_methods(["GET", "POST"])
def export_menages(request):
    """?fmt=xlsx (défaut) | csv. Filtres et `ids` (liste d'identifiants), en GET ou POST."""
    params = request.POST if request.method == "POST" else request.GET
    fmt = params.get("fmt", "xlsx").lower()
    if fmt not in ("xlsx", "csv"):
        return JsonResponse({"detail": "fmt attendu : xlsx ou csv"}, status=400)

    qs = avec_details_menage(menages_filtres(params)).order_by("code_men")
    titres = [t for _, t in COLONNES_MENAGE]
    cles = [k for k, _ in COLONNES_MENAGE]
    jour = date.today().isoformat()

    def valeurs(m):
        ligne = _ligne_menage(m)
        return [ligne[k] for k in cles]

    if fmt == "csv":
        def flux():
            ecrivain = csv.writer(_Echo(), delimiter=";")
            yield "\ufeff"
            yield ecrivain.writerow(titres)
            for m in qs.iterator(chunk_size=2000):
                yield ecrivain.writerow([_cellule(v) for v in valeurs(m)])
        rep = StreamingHttpResponse(flux(), content_type="text/csv; charset=utf-8")
        rep["Content-Disposition"] = f'attachment; filename="menages_{jour}.csv"'
        return rep

    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Ménages")
    _entete_xlsx(ws, titres)
    n = 0
    for m in qs.iterator(chunk_size=2000):
        ws.append([_valeur_xlsx(v) for v in valeurs(m)])
        n += 1
    ws.auto_filter.ref = f"A1:{get_column_letter(len(titres))}{n + 1}"
    tampon = io.BytesIO()
    wb.save(tampon)
    rep = HttpResponse(
        tampon.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    rep["Content-Disposition"] = f'attachment; filename="menages_{jour}.xlsx"'
    return rep

# ── SIG : téléchargements massifs par circonscription ──────────────

NIVEAUX_SIG = ["district", "region", "departement", "sous_prefecture", "localite", "quartier"]
LABEL_NIVEAU = {"district": "District", "region": "Région", "departement": "Département",
                "sous_prefecture": "Sous-préfecture", "localite": "Localité", "quartier": "Quartier"}


class GeoJSON6(Func):
    """Géométrie exacte, 6 décimales (≈ 10 cm)."""
    template = "ST_AsGeoJSON(%(expressions)s, 6)"
    output_field = TextField()


@api_view(["GET"])
def sig_arbre(request):
    """Arbre administratif à plat : [id, id_parent, nom] par niveau."""
    return Response({
        "district": list(District.objects.order_by("lib_dist").values_list("id_dist", "lib_dist")),
        "region": list(Region.objects.order_by("lib_reg").values_list("id_reg", "id_dist", "lib_reg")),
        "departement": list(Departement.objects.order_by("lib_dept").values_list("id_dept", "id_reg", "lib_dept")),
        "sous_prefecture": list(SousPrefecture.objects.order_by("lib_s_pref").values_list("id_s_pref", "id_dept", "lib_s_pref")),
        "localite": list(Localite.objects.order_by("lib_loc").values_list("id_loc", "id_s_pref", "lib_loc")),
        "quartier": list(Quartier.objects.filter(id_loc__isnull=False).order_by("lib_quar")
                         .values_list("id_quar", "id_loc", "lib_quar")),
    })


def resoudre_circonscriptions(params):
    """
    Nœuds cochés → zones couvertes. Un nœud couvre tout son sous-arbre.
    Renvoie des ensembles d'identifiants : district, region, departement,
    sous_prefecture, localite (couvertes) et quartier (cochés directement).
    """
    sel = {n: [int(v) for v in liste_valeurs(params, n)] for n in NIVEAUX_SIG}
    reg = set(sel["region"])
    if sel["district"]:
        reg |= set(Region.objects.filter(id_dist__in=sel["district"]).values_list("id_reg", flat=True))
    dep = set(sel["departement"])
    if reg:
        dep |= set(Departement.objects.filter(id_reg__in=reg).values_list("id_dept", flat=True))
    sp = set(sel["sous_prefecture"])
    if dep:
        sp |= set(SousPrefecture.objects.filter(id_dept__in=dep).values_list("id_s_pref", flat=True))
    loc = set(sel["localite"])
    if sp:
        loc |= set(Localite.objects.filter(id_s_pref__in=sp).values_list("id_loc", flat=True))
    return {"district": set(sel["district"]), "region": reg, "departement": dep,
            "sous_prefecture": sp, "localite": loc, "quartier": set(sel["quartier"])}


def q_circonscription(c, prefixes):
    """Filtre « situé dans la sélection », à partir d'un ou plusieurs chemins vers Quartier."""
    cond = None
    for p in prefixes:
        part = Q(**{f"{p}__in": list(c["quartier"])}) | Q(**{f"{p}__id_loc__in": list(c["localite"])})
        cond = part if cond is None else cond | part
    return cond


class Couche:
    """champs : (nom court ≤ 10 car., titre, type C/N/F) ; lignes() : ([valeurs], géométrie GeoJSON texte | None)."""
    def __init__(self, nom, champs, lignes, label=0):
        self.nom, self.champs, self.lignes, self.label = nom, champs, lignes, label


# ── Rubriques géospatiales ──

ADMIN_SIG = [
    ("district", District, "id_dist", "lib_dist", "geo_dist", None),
    ("region", Region, "id_reg", "lib_reg", "geom_reg", "id_dist__lib_dist"),
    ("departement", Departement, "id_dept", "lib_dept", "geom_dept", "id_reg__lib_reg"),
    ("sous_prefecture", SousPrefecture, "id_s_pref", "lib_s_pref", "geo_s_pref", "id_dept__lib_dept"),
    ("localite", Localite, "id_loc", "lib_loc", "geo_loc", "id_s_pref__lib_s_pref"),
    ("quartier", Quartier, "id_quar", "lib_quar", None, "id_loc__lib_loc"),   # pas de géométrie
]


def couches_decoupage(c):
    couches = []
    for niveau, modele, f_id, f_nom, f_geom, f_parent in ADMIN_SIG:
        if niveau == "quartier":
            qs = modele.objects.filter(Q(id_quar__in=list(c["quartier"])) | Q(id_loc__in=list(c["localite"])))
        else:
            qs = modele.objects.filter(**{f"{f_id}__in": list(c[niveau])})
        qs = qs.order_by(f_nom)
        if not qs.exists():
            continue
        cols = [f_id, f_nom] + ([f_parent] if f_parent else [])
        if f_geom:
            qs = qs.annotate(geojson=GeoJSON6(f_geom))
            cols.append("geojson")

        def lignes(qs=qs, cols=cols, niveau=niveau, f_parent=f_parent, f_geom=f_geom):
            for r in qs.values_list(*cols).iterator(chunk_size=500):
                yield ([LABEL_NIVEAU[niveau], r[0], r[1], r[2] if f_parent else None],
                       r[-1] if f_geom else None)

        couches.append(Couche(niveau, [("niveau", "Niveau", "C"), ("id", "Identifiant", "N"),
                                       ("nom", "Nom", "C"), ("parent", "Parent", "C")], lignes, label=2))
    return couches


def couche_parcelles(c, statuts):
    base = "id_expl__id_men__id_quar"
    loc, sp = f"{base}__id_loc", f"{base}__id_loc__id_s_pref"
    cond = q_circonscription(c, [base])
    champs = [("code", "Code parcelle", "C"), ("statut", "Statut", "C"), ("sup_ha", "Superficie (ha)", "F"),
              ("annee", "Année", "N"), ("code_expl", "Code exploitant", "C"), ("nom_expl", "Exploitant", "C"),
              ("region", "Région", "C"), ("departem", "Département", "C"), ("sous_pref", "Sous-préfecture", "C"),
              ("localite", "Localité", "C"), ("quartier", "Quartier", "C"), ("zone_int", "Zone interdite", "C")]

    def lignes():
        for modele, statut in ((ParcelleCorrecte, "correcte"), (ParcelleIncorrecte, "incorrecte")):
            if statut not in statuts:
                continue
            cols = ["code_parc", "superficie_ha", "annee_mise_place", "id_expl__code_expl",
                    "id_expl__nom_expl", "id_expl__pren_expl",
                    f"{sp}__id_dept__id_reg__lib_reg", f"{sp}__id_dept__lib_dept",
                    f"{sp}__lib_s_pref", f"{loc}__lib_loc", f"{base}__lib_quar"]
            if modele is ParcelleCorrecte:
                cols.append("parcelle_zone_interdite")
            qs = (avec_superficie(modele.objects.filter(cond, geom_parc__isnull=False))
                  .annotate(geojson=GeoJSON6("geom_parc")).order_by("id_parc")
                  .values_list(*cols, "geojson"))
            for r in qs.iterator(chunk_size=1000):
                nom = ((r[4] or "") + " " + (r[5] or "")).strip() or None
                zone = r[11] if modele is ParcelleCorrecte else None
                yield [r[0], statut, r[1], r[2], r[3], nom, r[6], r[7], r[8], r[9], r[10], zone], r[-1]

    return [Couche("parcelles", champs, lignes)]


# ── Rubriques attributaires : (titres, générateur de lignes) ──

def rubrique_menages(c):
    qs = avec_details_menage(Menage.objects.filter(q_circonscription(c, ["id_quar"]))).order_by("code_men")
    cles = [k for k, _ in COLONNES_MENAGE]

    def lignes():
        for m in qs.iterator(chunk_size=3000):   # chunk un peu plus gros
            ligne = _ligne_menage(m)
            yield [ligne[k] for k in cles]
    return [t for _, t in COLONNES_MENAGE], lignes()


def rubrique_denombrements(c):
    cond = q_circonscription(c, ["id_quar", "id_men__id_quar"])
    qs = avec_details_denomb(Denombrement.objects.filter(cond)).order_by("id_denomb")
    cles = [k for k, _ in COLONNES_DENOMB]

    def lignes():
        for d in qs.iterator(chunk_size=2000):
            ligne = _ligne_denombrement(d)
            yield [ligne[k] for k in cles]
    return [t for _, t in COLONNES_DENOMB], lignes()


# Données d'identité et de pièces : volontairement exclues de l'export de masse
EXPL_EXCLUS = {"lien_photo", "justificatif_identite", "numero_justicatif", "nb_justificatif_identite",
               "numero_securite_social", "photo_cmu"}


def rubrique_exploitants(c):
    champs = [f.name for f in Exploitant._meta.concrete_fields
              if not f.is_relation and f.name not in EXPL_EXCLUS]
    titres = [n.replace("_", " ").capitalize() for n in champs] + [
        "Niveau d'instruction", "Code ménage", "Quartier", "Localité", "Sous-préfecture",
        "Département", "Région", "District", "Nb parcelles"]
    qs = (Exploitant.objects.filter(q_circonscription(c, ["id_men__id_quar"]))
          .select_related("id_niv", "id_men__id_quar__id_loc__id_s_pref__id_dept__id_reg__id_dist")
          .annotate(nb_parcelles=Count("parcellecorrecte")).order_by("code_expl"))

    def lignes():
        for e in qs.iterator(chunk_size=2000):
            q = _suivre(e.id_men, "id_quar")
            loc = _suivre(q, "id_loc")
            sp = _suivre(loc, "id_s_pref")
            dept = _suivre(sp, "id_dept")
            reg = _suivre(dept, "id_reg")
            yield [getattr(e, n) for n in champs] + [
                _suivre(e.id_niv, "lib_niv"), _suivre(e.id_men, "code_men"), _suivre(q, "lib_quar"),
                _suivre(loc, "lib_loc"), _suivre(sp, "lib_s_pref"), _suivre(dept, "lib_dept"),
                _suivre(reg, "lib_reg"), _suivre(reg, "id_dist", "lib_dist"), e.nb_parcelles]
    return titres, lignes()


# ── Écriture des formats ──

def _json_defaut(o):
    return float(o) if isinstance(o, Decimal) else str(o)


def _xml(v):
    return xml_escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", "" if v is None else str(v)))


def _flux_geojson(couches):
    yield '{"type":"FeatureCollection","features":['
    premier = True
    for c in couches:
        noms = [k for k, _, _ in c.champs]
        for valeurs, geom in c.lignes():
            props = json.dumps(dict(zip(noms, valeurs)), default=_json_defaut, ensure_ascii=False)
            yield ("" if premier else ",") + f'{{"type":"Feature","properties":{props},"geometry":{geom or "null"}}}'
            premier = False
    yield "]}"


def _kml_geom(g):
    t = g.get("type")
    if t == "Point":
        return f"<Point><coordinates>{g['coordinates'][0]},{g['coordinates'][1]}</coordinates></Point>"
    if t not in ("Polygon", "MultiPolygon"):
        return ""
    ring = lambda r: " ".join(f"{x},{y}" for x, y, *_ in r)
    polys = [g["coordinates"]] if t == "Polygon" else g["coordinates"]
    parts = []
    for rings in polys:
        trous = "".join(f"<innerBoundaryIs><LinearRing><coordinates>{ring(r)}</coordinates></LinearRing></innerBoundaryIs>"
                        for r in rings[1:])
        parts.append(f"<Polygon><outerBoundaryIs><LinearRing><coordinates>{ring(rings[0])}</coordinates>"
                     f"</LinearRing></outerBoundaryIs>{trous}</Polygon>")
    return parts[0] if len(parts) == 1 else f"<MultiGeometry>{''.join(parts)}</MultiGeometry>"


def _flux_kml(couches):
    yield ('<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
           '<Style id="p"><LineStyle><color>ff452f14</color><width>2</width></LineStyle>'
           '<PolyStyle><color>664f9a4f</color></PolyStyle></Style>')
    for c in couches:
        yield f"<Folder><name>{_xml(c.nom)}</name>"
        for valeurs, geom in c.lignes():
            data = "".join(f'<Data name="{k}"><value>{_xml(v)}</value></Data>'
                           for (k, _, _), v in zip(c.champs, valeurs) if v is not None)
            forme = _kml_geom(json.loads(geom)) if geom else ""
            yield (f"<Placemark><name>{_xml(valeurs[c.label])}</name><styleUrl>#p</styleUrl>"
                   f"<ExtendedData>{data}</ExtendedData>{forme}</Placemark>")
        yield "</Folder>"
    yield "</Document></kml>"


def _parties_polygone(g):
    polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
    parties = []
    for rings in polys:
        for i, anneau in enumerate(rings):
            pts = [(float(x), float(y)) for x, y, *_ in anneau]
            parties.append(_anneau_oriente(pts, horaire=(i == 0)))
    return parties


def _ecrire_shp(dossier, base, couche):
    """Écrit base.shp/.shx/.dbf/.prj/.cpg. Renvoie False si la couche est vide."""
    it = iter(couche.lignes())
    tampon, forme = [], None
    for valeurs, geom in it:                     # on attend la 1re géométrie pour fixer le type
        g = json.loads(geom) if geom else None
        tampon.append((valeurs, g))
        if g is not None:
            forme = shapefile.POINT if g["type"] == "Point" else shapefile.POLYGON
            break
    if not tampon:
        return False

    w = shapefile.Writer(os.path.join(dossier, base), shapeType=forme or shapefile.POLYGON, encoding="utf-8")
    for nom, _, kind in couche.champs:
        if kind == "N":
            w.field(nom, "N", size=18, decimal=0)
        elif kind == "F":
            w.field(nom, "N", size=18, decimal=6)
        else:
            w.field(nom, "C", size=100)

    def ajouter(valeurs, g):
        if g is None:
            w.null()
        elif g["type"] == "Point" and forme == shapefile.POINT:
            w.point(float(g["coordinates"][0]), float(g["coordinates"][1]))
        elif g["type"] in ("Polygon", "MultiPolygon") and forme == shapefile.POLYGON:
            w.poly(_parties_polygone(g))
        else:
            w.null()
        w.record(*[float(v) if isinstance(v, Decimal) else v for v in valeurs])

    for valeurs, g in tampon:
        ajouter(valeurs, g)
    for valeurs, geom in it:
        ajouter(valeurs, json.loads(geom) if geom else None)
    w.close()

    with open(os.path.join(dossier, f"{base}.prj"), "w") as f:
        f.write(WKT_WGS84)
    with open(os.path.join(dossier, f"{base}.cpg"), "w") as f:
        f.write("UTF-8")
    return True


def _reponse_shp(couches, nom):
    tmp = tempfile.TemporaryFile()               # supprimé à la fermeture par FileResponse
    ecrit = False
    with tempfile.TemporaryDirectory() as dossier:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for c in couches:
                base = re.sub(r"[^A-Za-z0-9_-]+", "_", c.nom)
                if _ecrire_shp(dossier, base, c):
                    ecrit = True
                    for ext in ("shp", "shx", "dbf", "prj", "cpg"):
                        z.write(os.path.join(dossier, f"{base}.{ext}"), f"{base}.{ext}")
    if not ecrit:
        tmp.close()
        return JsonResponse({"detail": "Aucune donnée dans cette sélection."}, status=404)
    tmp.seek(0)
    return FileResponse(tmp, as_attachment=True, filename=nom, content_type="application/zip")


def _reponse_attributs(titres, lignes, fmt, base):
    if fmt == "csv":
        def flux():
            ecr = csv.writer(_Echo(), delimiter=";")
            yield "\ufeff"
            yield ecr.writerow(titres)
            for l in lignes:
                yield ecr.writerow([_valeur_csv(v) for v in l])
        rep = StreamingHttpResponse(flux(), content_type="text/csv; charset=utf-8")
        rep["Content-Disposition"] = f'attachment; filename="{base}.csv"'
        return rep

    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Données")
    _entete_xlsx(ws, titres)
    n = 0
    for l in lignes:
        ws.append([_valeur_xlsx(v) for v in l])
        n += 1
    ws.auto_filter.ref = f"A1:{get_column_letter(len(titres))}{n + 1}"
    tampon = io.BytesIO()
    wb.save(tampon)
    rep = HttpResponse(tampon.getvalue(),
                       content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    rep["Content-Disposition"] = f'attachment; filename="{base}.xlsx"'
    return rep


@csrf_exempt                      # lecture seule : aucune donnée n'est modifiée
@require_http_methods(["POST"])
def export_sig(request):
    """
    POST rubrique=decoupage|parcelles|menages|exploitants|denombrements, fmt, 
    et les nœuds cochés : district, region, departement, sous_prefecture, localite, quartier
    (identifiants séparés par des virgules). Parcelles : statuts=correcte,incorrecte.
    """
    p = request.POST
    rubrique, fmt = p.get("rubrique", ""), p.get("fmt", "").lower()
    geo = rubrique in ("decoupage", "parcelles")
    if not geo and rubrique not in ("menages", "exploitants", "denombrements"):
        return JsonResponse({"detail": "Rubrique inconnue."}, status=400)
    if fmt not in (("geojson", "kml", "shp") if geo else ("xlsx", "csv")):
        return JsonResponse({"detail": "Format non disponible pour cette rubrique."}, status=400)

    c = resoudre_circonscriptions(p)
    if not any(c.values()):
        return JsonResponse({"detail": "Aucune circonscription sélectionnée."}, status=400)
    base = f"{rubrique}_{date.today().isoformat()}"

    if geo:
        if rubrique == "decoupage":
            couches = couches_decoupage(c)
        else:
            statuts = {s for s in (p.get("statuts") or "").split(",") if s in ("correcte", "incorrecte")}
            if not statuts:
                return JsonResponse({"detail": "Choisissez au moins un statut de parcelle."}, status=400)
            couches = couche_parcelles(c, statuts)
        if not couches:
            return JsonResponse({"detail": "Aucune donnée dans cette sélection."}, status=404)

        if fmt == "shp":
            return _reponse_shp(couches, f"{base}_shp.zip")
        if fmt == "kml":
            rep = StreamingHttpResponse(_flux_kml(couches), content_type="application/vnd.google-earth.kml+xml")
            rep["Content-Disposition"] = f'attachment; filename="{base}.kml"'
            return rep
        rep = StreamingHttpResponse(_flux_geojson(couches), content_type="application/geo+json")
        rep["Content-Disposition"] = f'attachment; filename="{base}.geojson"'
        return rep

    construire = {"menages": rubrique_menages, "exploitants": rubrique_exploitants,
                  "denombrements": rubrique_denombrements}[rubrique]
    titres, lignes = construire(c)
    return _reponse_attributs(titres, lignes, fmt, base)




    # ── Administration ─────────────────────────────────────────────────

def _depuis(dt):
    """'il y a 12 min' à partir d'une date."""
    if not dt:
        return None
    s = max(int((timezone.now() - dt).total_seconds()), 0)
    if s < 3600:
        return f"il y a {max(s // 60, 1)} min"
    if s < 86400:
        return f"il y a {s // 3600} h"
    return f"il y a {s // 86400} j"


@api_view(["GET"])
@permission_classes([droit("acces_admin")])
def admin_tableau_bord(request):
    parcelles = ParcelleCorrecte.objects
    anomalies = (
        avec_superficie(ParcelleCorrecte.objects).filter(superficie_ha__isnull=True).count()
        + parcelles.filter(geom_parc__isnull=True).count()
        + parcelles.filter(id_enqt__isnull=True).count()
        + Exploitant.objects.filter(_vide("contacts")).count()
    )

    activite = []
    for lot in ImportLot.objects.order_by("-cree_le")[:4]:
        if lot.statut == "publie":
            titre, genre = f"Import de {lot.nb_valides + lot.nb_avertissements} parcelles publié", "ok"
        elif lot.statut == "annule":
            titre, genre = "Publication annulée", "alerte"
        else:
            titre, genre = f"Import en brouillon : {lot.nom_fichier}", "import"
        activite.append({"titre": titre, "detail": f"Lot #{lot.id} · {_depuis(lot.publie_le or lot.cree_le)}", "genre": genre})
    if anomalies:
        activite.append({"titre": f"{anomalies} anomalies détectées",
                         "detail": "Superficie, contour, enquêteur ou contact manquants", "genre": "alerte"})

    utilisateurs = []
    for u in User.objects.prefetch_related("groups").order_by("-last_login", "-date_joined")[:6]:
        utilisateurs.append({
            "id": u.id, "nom": f"{u.first_name} {u.last_name}".strip() or u.username, "email": u.email,
            "role": role_de(u), "actif": u.is_active,
            "derniere_connexion": u.last_login.isoformat() if u.last_login else None})

    return Response({
        "compteurs": {
            "exploitants": Exploitant.objects.count(),
            "parcelles": parcelles.count(),
            "menages": Menage.objects.count(),
            "enquetes": Enquete.objects.count(),
            "imports": ImportLot.objects.count(),
            "utilisateurs": AuthUser.objects.count(),
            "anomalies": anomalies,
        },
        "utilisateurs": utilisateurs,
        "activite": activite,
        "mis_a_jour": timezone.now().isoformat(),
    })


@api_view(["GET"])
@permission_classes([droit("acces_admin")])
def admin_exploitants(request):
    """Tableau « Tous les exploitants » : filtres district et statut, pagination."""
    sans_contour = Count("parcellecorrecte", filter=Q(parcellecorrecte__geom_parc__isnull=True))
    qs = (
        Exploitant.objects
        .select_related("id_men__id_quar__id_loc__id_s_pref__id_dept__id_reg__id_dist")
        .annotate(nb=Count("parcellecorrecte"), sans_contour=sans_contour)
        .filter(nb__gt=0)
    )
    districts = liste_valeurs(request.query_params, "district_id")
    if districts:
        qs = qs.filter(id_men__id_quar__id_loc__id_s_pref__id_dept__id_reg__id_dist__in=districts)
    statut = request.query_params.get("statut", "")
    if statut == "valide":
        qs = qs.filter(sans_contour=0)
    elif statut == "erreur_gps":
        qs = qs.filter(sans_contour__gt=0)
    for mot in request.query_params.get("q", "").strip().split()[:5]:
        qs = qs.filter(Q(nom_expl__icontains=mot) | Q(pren_expl__icontains=mot) | Q(code_expl__icontains=mot))

    # superficie par exploitant en une requête
    sup = dict(
        avec_superficie(ParcelleCorrecte.objects).values("id_expl")
        .annotate(s=Sum("superficie_ha")).values_list("id_expl", "s")
    )
    pagination = ExploitantPagination()
    page = pagination.paginate_queryset(qs.order_by("code_expl"), request)
    lignes = []
    for e in page:
        dist = _suivre(e.id_men, "id_quar", "id_loc", "id_s_pref", "id_dept", "id_reg", "id_dist")
        lignes.append({
            "id": e.id_expl, "code": e.code_expl, "nom": e.nom_expl, "prenom": e.pren_expl,
            "contacts": e.contacts, "district": _suivre(dist, "lib_dist"),
            "parcelles": e.nb, "superficie": round(float(sup.get(e.id_expl) or 0), 2),
            "statut": "erreur_gps" if e.sans_contour else "valide",
        })
    return pagination.get_paginated_response(lignes)


# ── Droits, rôles, journal ─────────────────────────────────────────
PAGES = ["voir_denombrement", "voir_menage", "voir_carte", "voir_exploitants", "voir_statistique"]

ROLES = ["Super-admin", "Admin", "Superviseur", "Enquêteur","Client"]

DROITS_TOUS = ["voir_guide"] 

DROITS = [
    ("acces_admin", "Accéder au back-office"),
    ("voir_donnees", "Consulter les données"),
    ("exporter", "Exporter les données"),
    ("importer", "Importer des fichiers"),
    ("publier", "Publier ou annuler un lot"),
    ("gerer_utilisateurs", "Gérer utilisateurs et rôles"),
    ("gerer_referentiels", "Gérer les référentiels"),
    ("voir_logs", "Consulter les logs"),
    ("parametres", "Modifier les paramètres"),
    ("sauvegardes", "Gérer les sauvegardes"),
    ("voir_guide", "Voir le guide d'aide"),

    #----------------DROITS DES CLIENTS ---------------------
    ("voir_denombrement", "Voir le dénombrement"),
    ("voir_menage", "Voir les ménages"),
    ("voir_carte", "Voir la carte"),
    ("voir_exploitants", "Voir les exploitants"),
    ("voir_statistique", "Voir les statistiques"),
    ("voir_donnees_validees", "Voir les données validées"),
]

CODES_DROITS = [c for c, _ in DROITS]

DROITS_DEFAUT = {
    "Admin": ["acces_admin", "voir_donnees", "exporter", "importer", "publier", "gerer_referentiels", "voir_logs",*PAGES,"voir_donnees_validees","voir_guide"],
    "Superviseur": ["voir_donnees", "exporter", "importer",*PAGES,"voir_guide"],
    "Enquêteur": ["voir_donnees",*PAGES,"voir_guide"],
    "Client":["voir_donnees", *PAGES,"voir_donnees","voir_guide"],

}


def _semer_droits():
    """Remplit les droits par défaut des rôles jamais semés (sans écraser ceux déjà réglés)."""
    ligne = Parametre.objects.filter(cle="roles_semes").first()
    deja = set(filter(None, (ligne.valeur if ligne else "").split(",")))
    manquants = [r for r in DROITS_DEFAUT if r not in deja]
    if not manquants:
        return
    for role in manquants:
        if not RoleDroit.objects.filter(role=role).exists():
            RoleDroit.objects.bulk_create([RoleDroit(role=role, droit=d) for d in DROITS_DEFAUT[role]])
    Parametre.objects.update_or_create(
        cle="roles_semes", defaults={"valeur": ",".join(sorted(deja | set(manquants)))})


def role_de(u):
    if u.is_superuser:
        return "Super-admin"
    noms = {g.name for g in u.groups.all()}
    return next((r for r in ROLES[1:] if r in noms), "Utilisateur")


def droits_de(u):
    if u.is_superuser:
        return CODES_DROITS
    _semer_droits()
    role = role_de(u)
    # Sans ligne pour ce droit dans la matrice, il est accordé : décocher l'enregistre explicitement
    ligne = Parametre.objects.filter(cle="droits_tous_semes").first()
    deja = set(filter(None, (ligne.valeur if ligne else "").split(",")))
    for d in DROITS_TOUS:
        if d not in deja:
            for r in ROLES[1:]:
                RoleDroit.objects.get_or_create(role=r, droit=d)
            deja.add(d)
            Parametre.objects.update_or_create(
                cle="droits_tous_semes", defaults={"valeur": ",".join(sorted(deja))})
    return list(RoleDroit.objects.filter(role=role).values_list("droit", flat=True))


def a_droit(u, droit):
    return droit in droits_de(u)

def droit_import(request, nom_action=None):
    u = request.user
    return bool(u and u.is_authenticated and u.is_active and a_droit(u, nom_action))



# class DonneesValideesPermission(BasePermission):
#     """Lecture : voir_donnees_validees. Import : importer. Publication / annulation : publier."""
#     message = "Droit insuffisant."

#     def has_permission(self, request, view):
#         u = request.user
#         if not (u and u.is_authenticated and u.is_active):
#             return False
#         requis = getattr(view, "cls", None)  # inutilisé : le droit est fixé par le décorateur ci-dessous
#         return a_droit(u, "voir_donnees_validees")



def journaliser(request, action, cible="", detail="", utilisateur=None):
    u = getattr(request, "user", None)
    nom = utilisateur if utilisateur is not None else (u.username if u and u.is_authenticated else "")
    JournalActivite.objects.create(
        utilisateur=nom, action=action, cible=str(cible)[:200], detail=detail,
        ip=request.META.get("REMOTE_ADDR"))


def _json_user(u):
    return {
        "id": u.id, "username": u.username, "prenom": u.first_name, "nom_famille": u.last_name,
        "nom": f"{u.first_name} {u.last_name}".strip() or u.username, "email": u.email,
        "role": role_de(u), "actif": u.is_active,
        "derniere_connexion": u.last_login.isoformat() if u.last_login else None,
    }


def _poser_role(u, role):
    u.groups.clear()
    u.is_superuser = role == "Super-admin"
    u.is_staff = role in ("Super-admin", "Admin")
    u.save(update_fields=["is_superuser", "is_staff"])
    if role in ROLES[1:]:
        u.groups.add(Group.objects.get_or_create(name=role)[0])


# ── Connexion ──

@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def auth_login(request):
    nom = str(request.data.get("username", "")).strip()
    u = authenticate(username=nom, password=str(request.data.get("password", "")))
    if not u or not u.is_active:
        journaliser(request, "connexion_echec", nom, utilisateur=nom)
        return Response({"detail": "Identifiant ou mot de passe incorrect."}, status=400)
    token, _ = Token.objects.get_or_create(user=u)
    u.last_login = timezone.now()
    u.save(update_fields=["last_login"])
    journaliser(request, "connexion", nom, utilisateur=nom)
    return Response({"token": token.key, "user": {**_json_user(u), "droits": droits_de(u)}})


@api_view(["GET"])
@permission_classes([droit("voir_donnees")])
def auth_me(request):
    return Response({**_json_user(request.user), "droits": droits_de(request.user)})


@api_view(["POST"])
@permission_classes([droit("voir_donnees")])
def auth_logout(request):
    Token.objects.filter(user=request.user).delete()
    journaliser(request, "deconnexion", request.user.username)
    return Response(status=204)


# ── Utilisateurs ──

@api_view(["GET", "POST"])
@permission_classes([droit("gerer_utilisateurs")])
def admin_utilisateurs(request):
    if request.method == "GET":
        qs = User.objects.prefetch_related("groups").order_by("username")
        for mot in request.query_params.get("q", "").strip().split()[:4]:
            qs = qs.filter(Q(username__icontains=mot) | Q(first_name__icontains=mot)
                           | Q(last_name__icontains=mot) | Q(email__icontains=mot))
        pagination = ExploitantPagination()
        page = pagination.paginate_queryset(qs, request)
        return pagination.get_paginated_response([_json_user(u) for u in page])

    d = request.data
    username, mdp, role = str(d.get("username", "")).strip(), str(d.get("password", "")), d.get("role", "Enquêteur")
    if not username:
        return Response({"detail": "Identifiant obligatoire."}, status=400)
    if len(mdp) < 8:
        return Response({"detail": "Mot de passe : 8 caractères minimum."}, status=400)
    if role not in ROLES:
        return Response({"detail": "Rôle inconnu."}, status=400)
    if role == "Super-admin" and not request.user.is_superuser:
        return Response({"detail": "Seul un Super-admin peut créer un Super-admin."}, status=403)
    if User.objects.filter(username__iexact=username).exists():
        return Response({"detail": "Cet identifiant existe déjà."}, status=409)
    u = User.objects.create_user(
        username=username, password=mdp, email=str(d.get("email", "")).strip(),
        first_name=str(d.get("prenom", "")).strip(), last_name=str(d.get("nom_famille", "")).strip())
    _poser_role(u, role)
    journaliser(request, "utilisateur_cree", username, f"Rôle : {role}")
    return Response(_json_user(u), status=201)


@api_view(["PATCH", "DELETE"])
@permission_classes([droit("gerer_utilisateurs")])
def admin_utilisateur(request, id_user):
    u = get_object_or_404(User, pk=id_user)
    moi = request.user
    dernier_super = u.is_superuser and User.objects.filter(is_superuser=True, is_active=True).count() <= 1
    if u.is_superuser and not moi.is_superuser:
        return Response({"detail": "Seul un Super-admin peut modifier un Super-admin."}, status=403)

    if request.method == "DELETE":
        if u.pk == moi.pk:
            return Response({"detail": "Vous ne pouvez pas supprimer votre propre compte."}, status=409)
        if dernier_super:
            return Response({"detail": "Impossible de supprimer le dernier Super-admin."}, status=409)
        nom = u.username
        u.delete()
        journaliser(request, "utilisateur_supprime", nom)
        return Response(status=204)

    d = request.data
    if "role" in d:
        if d["role"] not in ROLES:
            return Response({"detail": "Rôle inconnu."}, status=400)
        if d["role"] == "Super-admin" and not moi.is_superuser:
            return Response({"detail": "Seul un Super-admin peut attribuer ce rôle."}, status=403)
        if d["role"] != role_de(u) and (u.pk == moi.pk or (dernier_super and d["role"] != "Super-admin")):
            return Response({"detail": "Ce changement de rôle n'est pas autorisé pour ce compte."}, status=409)
    if "actif" in d and not d["actif"] and (u.pk == moi.pk or dernier_super):
        return Response({"detail": "Ce compte ne peut pas être suspendu."}, status=409)

    for champ, attr in (("prenom", "first_name"), ("nom_famille", "last_name"), ("email", "email")):
        if champ in d:
            setattr(u, attr, str(d[champ]).strip())
    if "actif" in d:
        u.is_active = bool(d["actif"])
    if d.get("password"):
        if len(str(d["password"])) < 8:
            return Response({"detail": "Mot de passe : 8 caractères minimum."}, status=400)
        u.set_password(str(d["password"]))
        Token.objects.filter(user=u).delete()          # déconnecte ses sessions
    u.save()
    if "role" in d:
        _poser_role(u, d["role"])
    journaliser(request, "utilisateur_modifie", u.username, ", ".join(k for k in d if k != "password"))
    return Response(_json_user(u))


# ── Rôles et permissions ──

@api_view(["GET", "PUT"])
@permission_classes([droit("gerer_utilisateurs")])
def admin_roles(request):
    _semer_droits()
    if request.method == "PUT":
        for role in ROLES[1:]:
            if role in request.data:
                valides = [x for x in request.data[role] if x in CODES_DROITS]
                with transaction.atomic():
                    RoleDroit.objects.filter(role=role).delete()
                    RoleDroit.objects.bulk_create([RoleDroit(role=role, droit=x) for x in valides])
        journaliser(request, "roles_modifies", "permissions")

    par_groupe = dict(Group.objects.annotate(n=Count("user")).values_list("name", "n"))
    par_groupe["Super-admin"] = User.objects.filter(is_superuser=True).count()
    return Response({
        "droits": [{"code": c, "label": l} for c, l in DROITS],
        "roles": [{
            "nom": r, "modifiable": r != "Super-admin", "utilisateurs": par_groupe.get(r, 0),
            "droits": CODES_DROITS if r == "Super-admin"
            else list(RoleDroit.objects.filter(role=r).values_list("droit", flat=True)),
        } for r in ROLES],
    })


# ── Référentiels ──

REFERENTIELS = {
    "campagnes": (Campagne, "id_campag", "annee", "Campagnes"),
    "milieux": (MilieuResidence, "id_milieu", "lib_mil", "Milieux de résidence"),
    "modes": (ModeFaireValoir, "id_mode", "lib_mode", "Modes de faire-valoir"),
    "niveaux": (NiveauInstruction, "id_niv", "lib_niv", "Niveaux d'instruction"),
}


def _utilise(obj):
    return any(getattr(obj, r.get_accessor_name()).exists()
               for r in obj._meta.related_objects if r.one_to_many)


@api_view(["GET"])
@permission_classes([droit("gerer_referentiels")])
def admin_referentiels(request):
    return Response([{"code": c, "label": lab, "total": m.objects.count()}
                     for c, (m, _, _, lab) in REFERENTIELS.items()])


@api_view(["GET", "POST"])
@permission_classes([droit("gerer_referentiels")])
def admin_referentiel(request, nom):
    if nom not in REFERENTIELS:
        return Response({"detail": "Référentiel inconnu."}, status=404)
    modele, pk, champ, _ = REFERENTIELS[nom]
    if request.method == "POST":
        libelle = str(request.data.get("libelle", "")).strip()
        if not libelle:
            return Response({"detail": "Libellé obligatoire."}, status=400)
        try:
            obj = modele.objects.create(**{champ: libelle})
        except IntegrityError:
            return Response({"detail": "Cette valeur existe déjà."}, status=409)
        journaliser(request, "referentiel_ajoute", nom, libelle)
        return Response({"id": getattr(obj, pk), "libelle": libelle}, status=201)
    return Response([{"id": i, "libelle": l}
                     for i, l in modele.objects.order_by(champ).values_list(pk, champ)])


@api_view(["PATCH", "DELETE"])
@permission_classes([droit("gerer_referentiels")])
def admin_referentiel_item(request, nom, id_item):
    if nom not in REFERENTIELS:
        return Response({"detail": "Référentiel inconnu."}, status=404)
    modele, pk, champ, _ = REFERENTIELS[nom]
    obj = get_object_or_404(modele, **{pk: id_item})
    if request.method == "DELETE":
        if _utilise(obj):
            return Response({"detail": "Cette valeur est utilisée par des données : suppression refusée."}, status=409)
        valeur = getattr(obj, champ)
        obj.delete()
        journaliser(request, "referentiel_supprime", nom, str(valeur))
        return Response(status=204)
    libelle = str(request.data.get("libelle", "")).strip()
    if not libelle:
        return Response({"detail": "Libellé obligatoire."}, status=400)
    setattr(obj, champ, libelle)
    try:
        obj.save()
    except IntegrityError:
        return Response({"detail": "Cette valeur existe déjà."}, status=409)
    journaliser(request, "referentiel_modifie", nom, libelle)
    return Response({"id": id_item, "libelle": libelle})


# ── Journal ──

@api_view(["GET"])
@permission_classes([droit("voir_logs")])
def admin_logs(request):
    qs = JournalActivite.objects.all()
    for mot in request.query_params.get("q", "").strip().split()[:4]:
        qs = qs.filter(Q(utilisateur__icontains=mot) | Q(cible__icontains=mot) | Q(detail__icontains=mot))
    if request.query_params.get("action"):
        qs = qs.filter(action=request.query_params["action"])
    pagination = ExploitantPagination()
    page = pagination.paginate_queryset(qs, request)

    # Comptes concernés par cette page, en une seule requête
    comptes = {u.username: u for u in
               User.objects.filter(username__in={l.utilisateur for l in page}).prefetch_related("groups")}

    resultats = []
    for l in page:
        u = comptes.get(l.utilisateur)
        resultats.append({
            "id": l.id, "date": l.date.isoformat(), "utilisateur": l.utilisateur,
            "role": role_de(u) if u else None,
            "prenom": u.first_name if u else None,
            "nom_famille": u.last_name if u else None,
            "action": l.action, "cible": l.cible, "detail": l.detail, "ip": l.ip,
        })
    rep = pagination.get_paginated_response(resultats)
    rep.data["actions"] = list(JournalActivite.objects.order_by().values_list("action", flat=True).distinct())
    return rep


# ── Paramètres ──

PARAMETRES = {
    "organisation": ("Nom de l'organisation", "Géoportail Anacarde", "texte"),
    "campagne": ("Campagne en cours", str(date.today().year), "texte"),
    "ha_min": ("Superficie minimale plausible d'une parcelle (ha)", "0.01", "nombre"),
    "ha_max": ("Superficie maximale plausible d'une parcelle (ha)", "500", "nombre"),
    "chevauchement": ("Seuil de chevauchement signalé (0 à 1)", "0.5", "ratio"),
}

def param(cle):
    ligne = Parametre.objects.filter(cle=cle).first()
    return ligne.valeur if ligne and ligne.valeur != "" else PARAMETRES[cle][1]


@api_view(["GET", "PUT"])
@permission_classes([droit("parametres")])
def admin_parametres(request):
    if request.method == "PUT":
        for cle, valeur in request.data.items():
            if cle not in PARAMETRES:
                continue
            valeur = str(valeur).strip().replace(",", ".") if PARAMETRES[cle][2] != "texte" else str(valeur).strip()
            if PARAMETRES[cle][2] != "texte":
                try:
                    n = float(valeur)
                except ValueError:
                    return Response({"detail": f"« {PARAMETRES[cle][0]} » doit être un nombre."}, status=400)
                if n < 0 or (PARAMETRES[cle][2] == "ratio" and n > 1):
                    return Response({"detail": f"Valeur hors limites : {PARAMETRES[cle][0]}."}, status=400)
            Parametre.objects.update_or_create(cle=cle, defaults={"valeur": valeur})
        journaliser(request, "parametres_modifies", "parametres", ", ".join(request.data.keys()))
    return Response([{"cle": c, "label": l, "type": t, "valeur": param(c)} for c, (l, _, t) in PARAMETRES.items()])


# ── Sauvegardes ──

DOSSIER_SAUVEGARDES = Path(getattr(settings, "BACKUP_DIR", Path(settings.BASE_DIR) / "sauvegardes"))
NOM_SAUVEGARDE = re.compile(r"^[\w.-]+\.dump$")


@api_view(["GET", "POST"])
@permission_classes([droit("sauvegardes")])
def admin_sauvegardes(request):
    DOSSIER_SAUVEGARDES.mkdir(parents=True, exist_ok=True)
    if request.method == "POST":
        bd = connection.settings_dict
        nom = f"anacarde_{timezone.now():%Y%m%d_%H%M%S}.dump"
        cmd = ["pg_dump", "-Fc", "-h", str(bd.get("HOST") or "localhost"), "-p", str(bd.get("PORT") or 5432),
               "-U", bd["USER"], "-f", str(DOSSIER_SAUVEGARDES / nom), bd["NAME"]]
        try:
            r = subprocess.run(cmd, env={**os.environ, "PGPASSWORD": str(bd.get("PASSWORD") or "")},
                               capture_output=True, text=True, timeout=1800)
        except FileNotFoundError:
            return Response({"detail": "pg_dump est introuvable sur le serveur (installe les outils client PostgreSQL)."}, status=501)
        if r.returncode != 0:
            (DOSSIER_SAUVEGARDES / nom).unlink(missing_ok=True)
            return Response({"detail": f"Échec de pg_dump : {r.stderr.strip()[:300]}"}, status=500)
        journaliser(request, "sauvegarde_creee", nom)
    fichiers = sorted(DOSSIER_SAUVEGARDES.glob("*.dump"), key=lambda f: f.stat().st_mtime, reverse=True)
    return Response([{"nom": f.name, "taille": f.stat().st_size,
                      "date": timezone.datetime.fromtimestamp(f.stat().st_mtime, timezone.get_current_timezone()).isoformat()}
                     for f in fichiers])


@api_view(["GET", "DELETE"])
@permission_classes([droit("sauvegardes")])
def admin_sauvegarde(request, nom):
    chemin = DOSSIER_SAUVEGARDES / nom
    if not NOM_SAUVEGARDE.match(nom) or not chemin.is_file():
        return Response({"detail": "Sauvegarde introuvable."}, status=404)
    if request.method == "DELETE":
        chemin.unlink()
        journaliser(request, "sauvegarde_supprimee", nom)
        return Response(status=204)
    journaliser(request, "sauvegarde_telechargee", nom)
    return FileResponse(open(chemin, "rb"), as_attachment=True, filename=nom)


# ── Versions de l'application ──────────────────────────────────────

TYPES_VERSION = ("majeure", "mineure", "patch")
ENVIRONNEMENTS = ("production", "preproduction", "developpement", "archivee")
FORMAT_VERSION = re.compile(r"^v?\d+\.\d+\.\d+([-.][\w.]+)?$")


def _json_version(v):
    return {"id": v.id, "numero": v.numero, "type": v.type, "environnement": v.environnement,
            "date": v.date_sortie.isoformat(), "notes": v.notes}


def _lire_version(d, existant=None):
    """Valide le corps de la requête. Renvoie (champs, erreur)."""
    numero = str(d.get("numero", existant.numero if existant else "")).strip()
    if not FORMAT_VERSION.match(numero):
        return None, "Numéro invalide : attendu comme v2.4.2 (trois nombres séparés par des points)."
    if not numero.startswith("v"):
        numero = "v" + numero
    type_ = d.get("type", existant.type if existant else "")
    env = d.get("environnement", existant.environnement if existant else "")
    if type_ not in TYPES_VERSION:
        return None, "Type inconnu."
    if env not in ENVIRONNEMENTS:
        return None, "Environnement inconnu."
    try:
        jour = date.fromisoformat(str(d.get("date", existant.date_sortie.isoformat() if existant else "")))
    except ValueError:
        return None, "Date invalide."
    doublon = AppVersion.objects.filter(numero__iexact=numero)
    if existant:
        doublon = doublon.exclude(pk=existant.pk)
    if doublon.exists():
        return None, f"La version {numero} existe déjà."
    return {"numero": numero, "type": type_, "environnement": env, "date_sortie": jour,
            "notes": str(d.get("notes", "")).strip()[:5000]}, None


def _un_seul_en_production(version):
    if version.environnement == "production":
        AppVersion.objects.filter(environnement="production").exclude(pk=version.pk).update(environnement="archivee")


@api_view(["GET", "POST"])
@permission_classes([droit("parametres")])
def admin_versions(request):
    if request.method == "GET":
        return Response([_json_version(v) for v in AppVersion.objects.all()])
    champs, erreur = _lire_version(request.data)
    if erreur:
        return Response({"detail": erreur}, status=400)
    with transaction.atomic():
        v = AppVersion.objects.create(**champs)
        _un_seul_en_production(v)
    journaliser(request, "version_creee", v.numero, f"{v.type} · {v.environnement}")
    return Response(_json_version(v), status=201)


@api_view(["PATCH", "DELETE"])
@permission_classes([droit("parametres")])
def admin_version(request, id_version):
    v = get_object_or_404(AppVersion, pk=id_version)
    if request.method == "DELETE":
        numero = v.numero
        v.delete()
        journaliser(request, "version_supprimee", numero)
        return Response(status=204)
    champs, erreur = _lire_version(request.data, v)
    if erreur:
        return Response({"detail": erreur}, status=400)
    with transaction.atomic():
        for k, val in champs.items():
            setattr(v, k, val)
        v.save()
        _un_seul_en_production(v)
    journaliser(request, "version_modifiee", v.numero)
    return Response(_json_version(v))


#------------------Fonction pour nettoyer le fichier Excel.

def _nettoyer_valeur(val):
    """Convertit les valeurs pandas (NaN, NaT...) en None ou str propre."""
    if pd.isna(val):
        return None
    if isinstance(val, (int, float)):
        return val
    return str(val).strip() or None


def _lire_classeurs(fichier):
    """
    Lit les 3 classeurs du fichier Excel.
    Retourne un dict avec les DataFrames.
    """
    try:
        xls = pd.ExcelFile(fichier)
    except Exception as e:
        raise ValueError(f"Impossible de lire le fichier Excel : {e}")

    classeurs_attendus = ["parcelles", "exploitants", "denombrements"]
    feuilles = {nom.lower(): nom for nom in xls.sheet_names}

    manquants = [c for c in classeurs_attendus if c not in feuilles]
    if manquants:
        raise ValueError(
            f"Classeur(s) manquant(s) : {', '.join(manquants)}. "
            f"Feuilles trouvées : {list(xls.sheet_names)}"
        )

    return {
        "parcelles": pd.read_excel(xls, sheet_name=feuilles["parcelles"], dtype=str),
        "exploitants": pd.read_excel(xls, sheet_name=feuilles["exploitants"], dtype=str),
        "denombrements": pd.read_excel(xls, sheet_name=feuilles["denombrements"], dtype=str),
    }


def _extraire_cles_parcelle(row):
    """Récupère uuid, code_exploitant et code_menage depuis une ligne du classeur parcelles."""
    # On tolère plusieurs orthographes possibles de colonnes
    uuid = (
        row.get("UUID")
        or row.get("uuid")
        or row.get("Uuid")
    )
    code_expl = (
        row.get("Code exploitant")
        or row.get("code exploitant")
        or row.get("Code_Exploitant")
        or row.get("code_exploitant")
    )
    code_men = (
        row.get("Code menage")
        or row.get("code menage")
        or row.get("Code_Menage")
        or row.get("code_menage")
    )
    return _nettoyer_valeur(uuid), _nettoyer_valeur(code_expl), _nettoyer_valeur(code_men)


@api_view(["GET", "POST"])
def imports_excel_collection(request):
    if request.method == "GET":
        lots = ImportExcelLot.objects.order_by("-cree_le")[:50]
        return Response([
            {
                "id": lot.id,
                "fichier": lot.nom_fichier,
                "statut": lot.statut,
                "cree_le": lot.cree_le.isoformat(),
                "nb_parcelles": lot.nb_parcelles,
                "nb_exploitants": lot.nb_exploitants,
                "nb_denombrements": lot.nb_denombrements,
                "nb_matches": lot.nb_matches,
                "nb_erreurs": lot.nb_erreurs,
            }
            for lot in lots
        ])

    # ---------- POST : Import du fichier Excel ----------
    fichier = request.FILES.get("fichier")
    if not fichier:
        return Response({"detail": "Aucun fichier envoyé."}, status=400)

    if not fichier.name.lower().endswith((".xlsx", ".xls")):
        return Response({"detail": "Le fichier doit être au format Excel (.xlsx ou .xls)."}, status=400)

    try:
        classeurs = _lire_classeurs(fichier)
    except ValueError as e:
        return Response({"detail": str(e)}, status=400)

    df_parcelles = classeurs["parcelles"]
    df_exploitants = classeurs["exploitants"]
    df_denombrements = classeurs["denombrements"]

    with transaction.atomic():
        lot = ImportExcelLot.objects.create(
            nom_fichier=fichier.name[:255],
            statut="brouillon",
        )

        # ----- Parcelles -----
        parcelles_obj = []
        erreurs_parcelles = 0
        for idx, row in df_parcelles.iterrows():
            data = {str(k): _nettoyer_valeur(v) for k, v in row.items()}
            uuid, code_expl, code_men = _extraire_cles_parcelle(data)

            msgs = []
            if not uuid:
                msgs.append({"niveau": "erreur", "texte": "UUID manquant"})
                erreurs_parcelles += 1

            parcelles_obj.append(
                StagingParcelleExcel(
                    lot=lot,
                    uuid=uuid or f"SANS_UUID_{idx}",
                    code_exploitant=code_expl,
                    code_menage=code_men,
                    donnees=data,
                    statut="erreur" if msgs else "en_attente",
                    messages=msgs,
                )
            )

        StagingParcelleExcel.objects.bulk_create(parcelles_obj, batch_size=500)

        # ----- Exploitants -----
        exploitants_obj = []
        for idx, row in df_exploitants.iterrows():
            data = {str(k): _nettoyer_valeur(v) for k, v in row.items()}
            code_expl = (
                data.get("Code exploitant")
                or data.get("code exploitant")
                or data.get("Code_Exploitant")
                or data.get("code_exploitant")
            )
            code_men = (
                data.get("Code menage")
                or data.get("code menage")
                or data.get("Code_Menage")
                or data.get("code_menage")
            )
            uuid = data.get("UUID") or data.get("uuid")

            exploitants_obj.append(
                StagingExploitantExcel(
                    lot=lot,
                    uuid=_nettoyer_valeur(uuid),
                    code_exploitant=_nettoyer_valeur(code_expl) or f"SANS_CODE_{idx}",
                    code_menage=_nettoyer_valeur(code_men),
                    donnees=data,
                )
            )

        StagingExploitantExcel.objects.bulk_create(exploitants_obj, batch_size=500)

        # ----- Dénombrements -----
        denombrements_obj = []
        for idx, row in df_denombrements.iterrows():
            data = {str(k): _nettoyer_valeur(v) for k, v in row.items()}
            code_men = (
                data.get("Code menage")
                or data.get("code menage")
                or data.get("Code_Menage")
                or data.get("code_menage")
                or data.get("Q.15 Numero du menage")  # secours possible
            )
            num_quest = (
                data.get("Q.2 Numero du questionnaire")
                or data.get("Numero du questionnaire")
                or data.get("num_questionnaire")
            )
            uuid = data.get("UUID") or data.get("uuid")

            denombrements_obj.append(
                StagingDenombrementExcel(
                    lot=lot,
                    uuid=_nettoyer_valeur(uuid),
                    code_menage=_nettoyer_valeur(code_men),
                    num_questionnaire=_nettoyer_valeur(num_quest),
                    donnees=data,
                )
            )

        StagingDenombrementExcel.objects.bulk_create(denombrements_obj, batch_size=500)

        # Mise à jour des compteurs
        lot.nb_parcelles = len(parcelles_obj)
        lot.nb_exploitants = len(exploitants_obj)
        lot.nb_denombrements = len(denombrements_obj)
        lot.nb_erreurs = erreurs_parcelles
        lot.save()
    

    # Journalisation
    journaliser(
        request,
        action="import_excel",
        cible=f"Lot Excel #{lot.id}",
        detail=(
            f"Fichier « {lot.nom_fichier} » – "
            f"{lot.nb_parcelles} parcelles, "
            f"{lot.nb_exploitants} exploitants, "
            f"{lot.nb_denombrements} dénombrements"),)
    return Response(
        {
            "id": lot.id,
            "fichier": lot.nom_fichier,
            "statut": lot.statut,
            "nb_parcelles": lot.nb_parcelles,
            "nb_exploitants": lot.nb_exploitants,
            "nb_denombrements": lot.nb_denombrements,
            "nb_erreurs": lot.nb_erreurs,
            "message": "Fichier Excel importé avec succès dans le staging.",
        },
        status=201,
    )


@api_view(["GET", "DELETE"])
def import_excel_detail(request, id_lot):
    lot = get_object_or_404(ImportExcelLot, pk=id_lot)

    if request.method == "DELETE":
        if lot.statut == "publie":
            return Response(
                {"detail": "Impossible de supprimer un lot déjà publié."},
                status=409,
            )
        lot.delete()
        journaliser(request, "suppression_excel", f"Lot Excel #{lot.id}", lot.nom_fichier)
        return Response(status=204)

    # GET
    return Response({
        "id": lot.id,
        "fichier": lot.nom_fichier,
        "statut": lot.statut,
        "cree_le": lot.cree_le.isoformat(),
        "synchronise_le": lot.synchronise_le.isoformat() if lot.synchronise_le else None,
        "publie_le": lot.publie_le.isoformat() if lot.publie_le else None,
        "nb_parcelles": lot.nb_parcelles,
        "nb_exploitants": lot.nb_exploitants,
        "nb_denombrements": lot.nb_denombrements,
        "nb_matches": lot.nb_matches,
        "nb_erreurs": lot.nb_erreurs,
    })



@api_view(["POST"])
def synchroniser(request):
    id_lot_sig = request.data.get("id_lot_sig")
    id_lot_excel = request.data.get("id_lot_excel")

    if not id_lot_sig or not id_lot_excel:
        return Response(
            {"detail": "id_lot_sig et id_lot_excel sont obligatoires."},
            status=400,
        )

    try:
        lot_sig = ImportLot.objects.get(pk=id_lot_sig)
        lot_excel = ImportExcelLot.objects.get(pk=id_lot_excel)
    except (ImportLot.DoesNotExist, ImportExcelLot.DoesNotExist):
        return Response({"detail": "Lot SIG ou Excel introuvable."}, status=404)

    # On ne resynchronise pas un lot Excel déjà publié
    if lot_excel.statut == "publie":
        return Response(
            {"detail": "Ce lot Excel a déjà été publié."},
            status=409,
        )

    with transaction.atomic():
        # Nettoyage des anciens matches de ces deux lots
        SynchronisationMatch.objects.filter(
            lot_sig=lot_sig,
            lot_excel=lot_excel,
        ).delete()

        # Index des parcelles Excel par UUID
        staging_parcelles = {
            sp.uuid: sp
            for sp in StagingParcelleExcel.objects.filter(lot=lot_excel)
            if sp.uuid
        }

        # Index des exploitants par code_exploitant
        staging_exploitants = defaultdict(list)
        for se in StagingExploitantExcel.objects.filter(lot=lot_excel):
            if se.code_exploitant:
                staging_exploitants[se.code_exploitant].append(se)

        # Index des dénombrements par code_menage
        staging_denombrements = defaultdict(list)
        for sd in StagingDenombrementExcel.objects.filter(lot=lot_excel):
            if sd.code_menage:
                staging_denombrements[sd.code_menage].append(sd)

        matches_crees = []
        rows_preview = []

        # On parcourt les parcelles SIG valides
        parcelles_sig = ImportParcelle.objects.filter(
            lot=lot_sig
        ).exclude(statut="erreur")

        for p in parcelles_sig:
            uuid = (p.uuid_parcelle or "").strip()
            props = p.proprietes or {}

            # Données SIG pour le preview
            name = props.get("name") or props.get("nom") or None
            code = p.code
            superficie = float(p.superficie_ha) if p.superficie_ha is not None else None
            observatio = props.get("observatio") or props.get("observation") or props.get("obs") or None

            staging_p = staging_parcelles.get(uuid) if uuid else None

            if not staging_p:
                # Pas de correspondance Excel
                match = SynchronisationMatch.objects.create(
                    lot_sig=lot_sig,
                    lot_excel=lot_excel,
                    import_parcelle=p,
                    uuid=uuid or "",
                    code_parcelle=code,
                    statut="non_matche_sig",
                    messages=[{"niveau": "avertissement", "texte": "Aucune parcelle Excel trouvée pour cet UUID."}],
                )
                matches_crees.append(match)
                continue

            code_expl = staging_p.code_exploitant
            code_men = staging_p.code_menage

            # Recherche exploitant
            expl_list = staging_exploitants.get(code_expl, []) if code_expl else []
            staging_e = expl_list[0] if len(expl_list) == 1 else None

            # Recherche dénombrement
            den_list = staging_denombrements.get(code_men, []) if code_men else []
            staging_d = den_list[0] if len(den_list) == 1 else None

            messages = []
            statut = "matche"

            if not code_expl:
                messages.append({"niveau": "avertissement", "texte": "Code exploitant manquant dans Excel."})
            elif not staging_e:
                messages.append({"niveau": "avertissement", "texte": "Exploitant introuvable pour ce code."})
                statut = "conflit"

            if len(expl_list) > 1:
                messages.append({"niveau": "avertissement", "texte": "Plusieurs exploitants pour le même code."})
                statut = "conflit"

            match = SynchronisationMatch.objects.create(
                lot_sig=lot_sig,
                lot_excel=lot_excel,
                import_parcelle=p,
                staging_parcelle=staging_p,
                staging_exploitant=staging_e,
                staging_denombrement=staging_d,
                uuid=uuid,
                code_parcelle=code,
                code_exploitant=code_expl,
                code_menage=code_men,
                statut=statut,
                messages=messages,
            )
            matches_crees.append(match)
            nb_matches = len([m for m in matches_crees if m.statut == "matche"])

            # Ligne pour le tableau de prévisualisation
            rows_preview.append({
                "name": name,
                "code": code,
                "superficie": superficie,
                "observatio": observatio,
                "code_exploitant": code_expl,
                "code_menage": code_men,
                "statut": statut,
            })

        # Mise à jour du lot Excel
        lot_excel.statut = "synchronise"
        lot_excel.synchronise_le = timezone.now()
        lot_excel.nb_matches = nb_matches
        lot_excel.save()

        #Mise à Jour du lot SIG
        lot_sig.statut = "synchronise"
        lot_sig.nb_valides = nb_matches          # validés = nombre de matches
        lot_sig.nb_avertissements = 0

        #Erreur ou doublons
        lot_sig.save(update_fields=["statut", "nb_valides", "nb_avertissements"])

        # Journalisation
        journaliser(
            request,
            action="synchronisation",
            cible=f"SIG#{lot_sig.id} + Excel#{lot_excel.id}",
            detail=f"{len(rows_preview)} correspondances trouvées sur {parcelles_sig.count()} parcelles SIG",
        )

    return Response({
        "lot_sig": lot_sig.id,
        "lot_excel": lot_excel.id,
        "total_matches": len(rows_preview),
        "rows": rows_preview,
    })

@api_view(["GET"])
def synchroniser_matches(request, id_lot_excel):
    lot_excel = get_object_or_404(ImportExcelLot, pk=id_lot_excel)

    matches = (
        SynchronisationMatch.objects
        .filter(lot_excel=lot_excel)
        .select_related("import_parcelle", "staging_parcelle")
        .order_by("id")
    )

    rows = []
    for m in matches:
        # On n’affiche que les lignes réellement matchées (ou selon ton besoin)
        if m.statut not in ("matche", "a_remplacer", "conflit"):
            continue

        props = (m.import_parcelle.proprietes if m.import_parcelle else {}) or {}
        name = props.get("name") or props.get("nom")
        superficie = (
            float(m.import_parcelle.superficie_ha)
            if m.import_parcelle and m.import_parcelle.superficie_ha is not None
            else None
        )
        observatio = (
            props.get("observatio")
            or props.get("observation")
            or props.get("obs")
        )

        rows.append({
            "name": name,
            "code": m.code_parcelle,
            "superficie": superficie,
            "observatio": observatio,
            "code_exploitant": m.code_exploitant,
            "code_menage": m.code_menage,
            "statut": m.statut,
        })

    return Response({
        "lot_excel": lot_excel.id,
        "total_matches": len(rows),
        "rows": rows,
    })


# Peupler la table exploitant
def _val(donnees, *cles):
    if not donnees:
        return None
    for c in cles:
        v = donnees.get(c)
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    return None


def _parse_date(val):
    if not val:
        return None
    val = str(val).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(val, fmt).date()
        except ValueError:
            continue
    return None

def _parse_int(val):
    if val is None:
        return None
    try:
        return int(float(str(val).replace(",", ".").strip()))
    except (ValueError, TypeError):
        return None


# =====================================================================
# 3. zones de denombrement
# =====================================================================
def peupler_zones_denombrement_depuis_excel(lot_excel):
    """zone_denombrement.code_zone ← Q.11 Numero ZD (dénombrements)"""
    codes = set()
    for row in StagingDenombrementExcel.objects.filter(lot=lot_excel).only("donnees"):
        data = row.donnees or {}
        code = _val(data, "Q.11 Numero ZD", "Numero ZD", "code_zone")
        if code:
            codes.add(str(code).strip())

    if not codes:
        return {"crees": 0,"existants": 0}

    existants = set(
        ZoneDenombrement.objects.filter(code_zone__in=codes)
        .values_list("code_zone", flat=True)
    )
    # normaliser pour la comparaison
    existants_norm = {str(c).strip() for c in existants}
    a_creer = [
        ZoneDenombrement(code_zone=c)
        for c in codes
        if c not in existants_norm 
    ]
    if not a_creer:
        return {"crees": 0, "existants": len(existants_norm)}

    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT setval(
              pg_get_serial_sequence('zone_denombrement', 'id_zone'),
              COALESCE((SELECT MAX(id_zone) FROM zone_denombrement), 1),
              true
            )
            """
        )
    
    # ignore_conflicts au cas où (PostgreSQL)
    ZoneDenombrement.objects.bulk_create(
        a_creer, batch_size=500, ignore_conflicts=True
    )

    return {"crees": len(a_creer),
        "existants": len(existants_norm)}


# =====================================================================
# 3. Localites
# =====================================================================
def peupler_localites_depuis_excel(lot_excel):
    """
    localite (lib_loc, id_s_pref, id_zone_denombrement)
    DISTINCT ON lib_loc — uniquement si absente.
    """
    sous_prefs = {
        (sp.lib_s_pref or "").strip().lower(): sp.id_s_pref
        for sp in SousPrefecture.objects.all()
        if sp.lib_s_pref
    }
    zones = {
        (z.code_zone or "").strip(): z.id_zone
        for z in ZoneDenombrement.objects.all()
        if z.code_zone
    }

    # lib_loc → meilleure ligne (DISTINCT ON)
    candidats = {}
    for row in StagingDenombrementExcel.objects.filter(lot=lot_excel).only("donnees"):
        data = row.donnees or {}
        lib_loc = _val(data, "Q.12 Localite", "Localite")
        if not lib_loc:
            continue
        key = lib_loc.strip()
        if key in candidats:
            continue

        lib_sp = _val(data, "Q.9 Sous-prefecture", "Sous-prefecture")
        code_zd = _val(data, "Q.11 Numero ZD", "Numero ZD")
        id_sp = sous_prefs.get((lib_sp or "").lower()) if lib_sp else None
        id_zone = zones.get((code_zd or "").strip()) if code_zd else None

        # INNER JOIN sous_prefecture + zone dans ton SQL
        if not id_sp or not id_zone:
            continue

        candidats[key] = {
            "lib_loc": key,
            "id_s_pref_id": id_sp,
            "id_zone_denombrement_id": id_zone,
        }

    if not candidats:
        return {"crees": 0}

    existants = set(
        Localite.objects.filter(lib_loc__in=list(candidats.keys()))
        .values_list("lib_loc", flat=True)
    )
    a_creer = [
        Localite(
            lib_loc=v["lib_loc"],
            id_s_pref_id=v["id_s_pref_id"],
            id_zone_denombrement_id=v["id_zone_denombrement_id"],
        )
        for k, v in candidats.items()
        if k not in existants
    ]
    if a_creer:
        Localite.objects.bulk_create(a_creer, batch_size=500)

    return {"crees": len(a_creer)}


# =====================================================================
# 3. Niveaux d' instruction
# =====================================================================
def peupler_niveaux_instruction_depuis_excel(lot_excel):
    """niveau_instruction.lib_niv ← Q.41 (exploitants)"""
    libs = set()
    for row in StagingExploitantExcel.objects.filter(lot=lot_excel).only("donnees"):
        data = row.donnees or {}
        lib = _val(data, "Q.41 Niveau d'instruction", "Niveau d'instruction")
        if lib:
            libs.add(lib)

    if not libs:
        return {"crees": 0}

    existants = {
        (n.lib_niv or "").strip().lower()
        for n in NiveauInstruction.objects.filter(lib_niv__in=list(libs))
    }
    # Comparaison insensible à la casse pour éviter doublons "Primaire"/"primaire"
    existants_all = {
        (n.lib_niv or "").strip().lower()
        for n in NiveauInstruction.objects.all()
        if n.lib_niv
    }

    a_creer = []
    vus = set()
    for lib in libs:
        k = lib.strip().lower()
        if k in existants_all or k in vus:
            continue
        vus.add(k)
        a_creer.append(NiveauInstruction(lib_niv=lib.strip()))

    if a_creer:
        NiveauInstruction.objects.bulk_create(a_creer, batch_size=500)

    return {"crees": len(a_creer)}


# =====================================================================
# 3.Mode Faire Valoir
# =====================================================================
def peupler_modes_faire_valoir_depuis_excel(lot_excel):
    """mode_faire_valoir.lib_mode ← Q.125 (parcelles)"""
    libs = set()
    for row in StagingParcelleExcel.objects.filter(lot=lot_excel).only("donnees"):
        data = row.donnees or {}
        lib = _val(data, "Q.125 Mode de faire-valoir", "Mode de faire-valoir")
        if lib:
            libs.add(lib)

    if not libs:
        return {"crees": 0}

    existants_all = {
        (m.lib_mode or "").strip().lower()
        for m in ModeFaireValoir.objects.all()
        if m.lib_mode
    }

    a_creer, vus = [], set()
    for lib in libs:
        k = lib.strip().lower()
        if k in existants_all or k in vus:
            continue
        vus.add(k)
        a_creer.append(ModeFaireValoir(lib_mode=lib.strip()))

    if a_creer:
        ModeFaireValoir.objects.bulk_create(a_creer, batch_size=500)

    return {"crees": len(a_creer)}


# =====================================================================
# 3. Quartiers
# =====================================================================
def peupler_quartiers_depuis_excel(lot_excel):
    """
    quartier : uniquement lib_quar absents.
    Joint localite + infos exploitant (réseaux, internet, santé, banque).
    """
    localites = {
        (l.lib_loc or "").strip().lower(): l.id_loc
        for l in Localite.objects.all()
        if l.lib_loc
    }

    # code_menage → données exploitant (premier trouvé)
    expl_par_menage = {}
    for row in StagingExploitantExcel.objects.filter(lot=lot_excel).only(
        "code_menage", "donnees"
    ):
        data = row.donnees or {}
        code_men = (
            row.code_menage
            or _val(data, "Code menage", "Q.14 Numero du menage")
        )
        if code_men and code_men not in expl_par_menage:
            expl_par_menage[code_men] = data

    candidats = {}  # lib_quar → champs
    for row in StagingDenombrementExcel.objects.filter(lot=lot_excel).only(
        "code_menage", "donnees"
    ):
        data = row.donnees or {}
        lib_quar = _val(data, "Q.13 Quartier/Campement", "Quartier/Campement")
        if not lib_quar:
            continue
        key = lib_quar.strip()
        if key in candidats:
            continue

        lib_loc = _val(data, "Q.12 Localite", "Localite")
        id_loc = localites.get((lib_loc or "").lower()) if lib_loc else None

        code_men = (
            row.code_menage
            or _val(data, "Q.15 Numero du menage", "Code menage")
        )
        ex = expl_par_menage.get(code_men, {}) if code_men else {}

        candidats[key] = {
            "lib_quar": key,
            "id_loc_id": id_loc,
            "reseau_accessible": _val(ex, "Q.70 Reseaux mobiles accessibles"),
            "acces_internet": _val(ex, "Q.71 Acces internet"),
            "infrastr_sante": _val(ex, "Q.72 Infrastructure de sante a proximite"),
            "structure_bancaire": _val(ex, "Q.79 Structures bancaires"),
        }

    if not candidats:
        return {"crees": 0}

    existants = {
        (q.lib_quar or "").strip().lower()
        for q in Quartier.objects.filter(
            lib_quar__in=[v["lib_quar"] for v in candidats.values()]
        )
    }
    # Sécurité casse
    existants_all = {
        (q.lib_quar or "").strip().lower()
        for q in Quartier.objects.all()
        if q.lib_quar
    }

    a_creer = []
    for key, v in candidats.items():
        if key.lower() in existants or key.lower() in existants_all:
            continue
        a_creer.append(
            Quartier(
                lib_quar=v["lib_quar"],
                id_loc_id=v["id_loc_id"],
                reseau_accessible=v["reseau_accessible"],
                acces_internet=v["acces_internet"],
                infrastr_sante=v["infrastr_sante"],
                structure_bancaire=v["structure_bancaire"],
            )
        )

    if a_creer:
        Quartier.objects.bulk_create(a_creer, batch_size=500)

    return {"crees": len(a_creer)}


# =====================================================================
# 3. EXPLOITANTS
# =====================================================================
def peupler_exploitants_depuis_excel(lot_excel):
    lignes = list(StagingExploitantExcel.objects.filter(lot=lot_excel))

    menages = {m.code_men: m.id_men for m in Menage.objects.all() if m.code_men}
    niveaux = {
        (n.lib_niv or "").strip().lower(): n.id_niv
        for n in NiveauInstruction.objects.all() if n.lib_niv
    }

    entries, vus = [], set()
    sans_menage = 0
    for row in lignes:
        data = row.donnees or {}
        code_expl = row.code_exploitant or _val(data, "Code exploitant", "code_exploitant")
        if not code_expl or code_expl in vus:
            continue
        vus.add(code_expl)

        code_men = row.code_menage or _val(data, "Q.14 Numero du menage", "Code menage")
        id_men = menages.get(code_men) if code_men else None
        if not id_men:
            sans_menage += 1

        lib_niv = _val(data, "Q.41 Niveau d'instruction")
        id_niv = niveaux.get((lib_niv or "").lower()) if lib_niv else None

        entries.append({
            "code_expl": code_expl,
            "nom_expl": _val(data, "Q.34 Nom"),
            "pren_expl": _val(data, "Q.35 Prenom(s)"),
            "date_nais": _parse_date(_val(data, "Q.36 Date de naissance")),
            "pays_nais": _val(data, "Q.37 Pays de naissance"),
            "lieu_nais": _val(data, "Q.38 Lieu de naissance"),
            "situa_mat": _val(data, "Q.40 Situation matrimoniale"),
            "profession": _val(data, "Q.42 Profession"),
            "nationalite": _val(data, "Q.47 Nationalite"),
            "contacts": _val(data, "Q.50 Contact principal"),
            "id_men_id": id_men,
            "id_niv_id": id_niv,
            "nom_declare": _val(data, "Q.31 Nom de l'exploitant (declare par representant)"),
            "pren_declare": _val(data, "Q.32 Prenom(s) de l'exploitant (declare par representant)"),
            "cont_declare": _val(data, "Q.33 Contact principal de l'exploitant (declare par representant)"),
            "sexe": _val(data, "Q.39 Sexe"),
            "formation_agricole": _val(data, "Q.43 A suivi une formation agricole"),
            "justificatif_identite": _val(data, "Q.45 Justificatif d'identite"),
            "numero_justicatif": _val(data, "Q.46 Numero du justificatif"),
            "nb_justificatif_identite": _val(data, "Q.49 Nb photo(s) du justificatif"),
            "a_batiment_stockage": _val(data, "Q.65 A un batiment de stockage"),
            "capacite_stockage": _val(data, "Q.66 Capacite de stockage (t)"),
            "a_machine_agricole": _val(data, "Q.67 A des machines agricoles"),
            "machine_agricole": _val(data, "Q.68 Machines agricoles"),
            "equipement_sechage": _val(data, "Q.69 Equipements de sechage"),
            "depense_sante": _val(data, "Q.75 Depenses de sante (FCFA)"),
            "a_compte_bancaire": _val(data, "Q.78 A un compte bancaire"),
            "raison_absence_compte_bancaire": _val(data, "Q.80 Raisons de l'absence de compte"),
            "raison_absence_compte_mobile_money": _val(data, "Q.83 Raisons de l'absence de mobile money"),
            "a_deja_utilise_compte_mobile_money": _val(data, "Q.84 A deja utilise le mobile money"),
            "montant_mensuel_transaction": _val(data, "Q.86 Montant mensuel des transactions (FCFA)"),
            "montant_max_transaction": _val(data, "Q.87 Montant max des transactions (FCFA)"),
            "benificie_cmu": _val(data, "Q.87a Beneficie de la CMU"),
            "numero_securite_social": _val(data, "Q.87b Numero de securite sociale"),
            "appartient_a_organisation_producteur": _val(data, "Q.88 Appartient a une organisation de producteurs"),
            "type_organisation": _val(data, "Q.89 Type d'organisation"),
            "specialisation_organisation": _val(data, "Q.90 Specialisation de l'organisation"),
            "participe_a_tontine": _val(data, "Q.91 Participe a une tontine"),
            "type_tontine": _val(data, "Q.92 Type de tontine"),
            "montant_tontine": _val(data, "Q.93 Montant de la tontine (FCFA)"),
            "nb_brouette": _val(data, "Q.100 Petits outils — Brouette (total)"),
            "nb_machette": _val(data, "Q.100 Petits outils — Machettes (total)"),
            "nb_atomisateur": _val(data, "Q.100 Petits outils — Atomiseur (total)"),
            "nb_bascule": _val(data, "Q.100 Petits outils — Bascule (total)"),
            "nb_tronconneuse": _val(data, "Q.100 Petits outils — Tronconneuse (total)"),
            "nb_atomobile": _val(data, "Q.101 Transport — Automobile (total)"),
            "nb_motocyclette": _val(data, "Q.101 Transport — Motocyclette (total)"),
            "nb_tricycle": _val(data, "Q.101 Transport — Tricycle (total)"),
            "nb_animaux_trait": _val(data, "Q.101 Transport — Animaux de trait (total)"),
            "nb_charette": _val(data, "Q.101 Transport — Charrette (total)"),
            "nb_autre_materiel": _val(data, "Q.101 Transport — Autres materiels (total)"),
            "exploitant_est_representant": _val(data, "Q.16 Etes-vous l'exploitant ?"),
            "nom_representant": _val(data, "Q.18 Nom du representant"),
            "prenom_representant": _val(data, "Q.19 Prenom(s) du representant"),
            "contact_representant": _val(data, "Q.29 Contact principal du representant"),
            "compte_mobile": _val(data, "Q.82 Comptes mobile money"),
            "nb_bicyclette": _val(data, "Q.101 Transport — Bicyclette (total)"),
        })

    CHAMPS = [k for k in entries[0].keys() if k != "code_expl"] if entries else []

    existants = {
        e.code_expl: e
        for e in Exploitant.objects.filter(code_expl__in=[x["code_expl"] for x in entries])
    }

    a_creer, a_maj = [], []
    for e in entries:
        if e["code_expl"] in existants:
            obj = existants[e["code_expl"]]
            for c in CHAMPS:
                setattr(obj, c, e[c])
            a_maj.append(obj)
        else:
            a_creer.append(Exploitant(code_expl=e["code_expl"], **{c: e[c] for c in CHAMPS}))

    if a_creer:
        Exploitant.objects.bulk_create(a_creer, batch_size=500)
    if a_maj:
        Exploitant.objects.bulk_update(a_maj, CHAMPS, batch_size=500)

    return {
        "crees": len(a_creer),
        "mis_a_jour": len(a_maj),
        "sans_menage": sans_menage,
        "total_uniques": len(vus),
    }

# =====================================================================
# 5. PARCELLES CORRECTES (batch SQL)
# =====================================================================
def peupler_parcelles_depuis_matches(lot_sig, lot_excel, *, autoriser_remplacement=True):
    statuts_ok = ["matche"]
    if autoriser_remplacement:
        statuts_ok.append("a_remplacer")

    matches = list(
        SynchronisationMatch.objects
        .filter(lot_sig=lot_sig, lot_excel=lot_excel, statut__in=statuts_ok)
        .select_related("import_parcelle", "staging_parcelle", "staging_exploitant")
    )

    exploitants = {e.code_expl: e.id_expl for e in Exploitant.objects.all() if e.code_expl}
    modes = {
        (m.lib_mode or "").strip().lower(): m.id_mode
        for m in ModeFaireValoir.objects.all() if m.lib_mode
    }
    enqueteurs = {
        (e.code_enqt or "").strip(): e.id_enqt
        for e in Enqueteur.objects.all() if e.code_enqt
    }

    prepares = []
    ignores = sans_expl = erreurs_geom = 0

    for m in matches:
        p_sig, p_ex = m.import_parcelle, m.staging_parcelle
        if not p_sig or not p_ex:
            ignores += 1
            continue

        data = p_ex.donnees or {}
        props_sig = p_sig.proprietes or {}
        code_parc = p_sig.code or m.code_parcelle or _val(props_sig, "code", "code_parc", "name")
        if not code_parc:
            ignores += 1
            continue

        code_expl = m.code_exploitant or _val(data, "Q.119 Numero exploitant", "Code exploitant")
        id_expl = exploitants.get(code_expl) if code_expl else None
        if not id_expl:
            sans_expl += 1
            continue

        geojson = p_sig.geojson
        if not geojson:
            erreurs_geom += 1
            continue

        lib_mode = _val(data, "Q.125 Mode de faire-valoir")
        id_mode = modes.get((lib_mode or "").lower()) if lib_mode else None

        enqt_data = (m.staging_exploitant.donnees if m.staging_exploitant else {}) or {}
        code_enqt = _val(enqt_data, "Q.3 Code de l'enqueteur", "code_enqt")
        id_enqt = enqueteurs.get(code_enqt) if code_enqt else None

        sup_tracee = (
            _val(data, "Superficie calculee depuis tracee (ha)", "superficie_calculee")
            or (str(p_sig.superficie_ha) if p_sig.superficie_ha is not None else None)
        )
        if sup_tracee:
            sup_tracee = str(sup_tracee).replace(".", ",")

        prepares.append({
            "match": m,
            "code_parc": code_parc,
            "geojson": geojson,
            "annee": _parse_int(_val(data, "Q.121 Annee de mise en place")),
            "sup_tracee": sup_tracee,
            "id_expl": id_expl,
            "id_mode": id_mode,
            "id_enqt": id_enqt,
            "surface_utilise": _val(data, "Q.123 Superficie en production (ha)"),
            "superficie_en_production": _val(data, "Q.123 Superficie en production (ha)"),
            "superficie_non_en_production": _val(data, "Q.124 Superficie non en production (ha)"),
            "nb_entretiens_par_campagne": _val(data, "Q.128 Nb entretiens par campagne"),
            "provenance_materiel_vegetal": _val(data, "Q.129 Provenance du materiel vegetal"),
            "certification": _val(data, "Q.130 Certification"),
            "access_service_conseil": _val(data, "Q.131 Acces a des services conseil"),
            "service_conseil_utilise": _val(data, "Q.132 Services conseil utilises"),
            "rehabilitation_effectue": _val(data, "Q.133 Rehabilitation effectuee"),
            "superficie_rehabilite": _val(data, "Q.134 Superficie rehabilitee (ha)"),
            "utilisation_engrais": _val(data, "Q.135 Utilisation d'engrais"),
            "traitement_phytosanitaire": _val(data, "Q.136 Traitements phytosanitaires"),
            "prix_engrais": _val(data, "Q.137 Engrais (FCFA)"),
            "prix_entretien_parcelle": _val(data, "Q.137 Entretien (FCFA)"),
            "prix_persticide": _val(data, "Q.137 Pesticides (FCFA)"),
            "prix_materiel_agricole": _val(data, "Q.137 Materiel agricole (FCFA)"),
            "anarcade_culture_principal": _val(data, "Q.140 Anacarde est la culture principale"),
            "culture_associe": _val(data, "Q.139 Cultures associees"),
            "nb_frequence_contractuel": _val(data, "Q.141 Contractuelle — frequence"),
            "effectif_contractuel": _val(data, "Q.141 Contractuelle — effectif"),
            "effectif_permanent": _val(data, "Q.141 Permanente — effectif"),
            "salaire_main_oeuvre_permanent": _val(data, "Q.142 Salaire main d'oeuvre permanente (FCFA)"),
            "parcelle_zone_interdite": _val(data, "Parcelle dans une zone interdite"),
            "uuid_parcelle": m.uuid or p_sig.uuid_parcelle,
        })

    if not prepares:
        return {
            "crees": 0, "mis_a_jour": 0, "ignores": ignores,
            "sans_exploitant": sans_expl, "erreurs_geometrie": erreurs_geom,
        }

    codes = [p["code_parc"] for p in prepares]
    existants = dict(
        ParcelleCorrecte.objects.filter(code_parc__in=codes)
        .values_list("code_parc", "id_parc")
    )

    rows_insert, rows_update = [], []
    match_updates = []  # (id_parc, id_expl, match_id)

    for p in prepares:
        vals = (
            p["annee"], p["geojson"], p["sup_tracee"],
            p["id_expl"], p["id_mode"], p["id_enqt"],
            p["surface_utilise"], p["superficie_en_production"], p["superficie_non_en_production"],
            p["nb_entretiens_par_campagne"], p["provenance_materiel_vegetal"], p["certification"],
            p["access_service_conseil"], p["service_conseil_utilise"],
            p["rehabilitation_effectue"], p["superficie_rehabilite"],
            p["utilisation_engrais"], p["traitement_phytosanitaire"],
            p["prix_engrais"], p["prix_entretien_parcelle"], p["prix_persticide"], p["prix_materiel_agricole"],
            p["anarcade_culture_principal"], p["culture_associe"],
            p["nb_frequence_contractuel"], p["effectif_contractuel"], p["effectif_permanent"],
            p["salaire_main_oeuvre_permanent"], p["parcelle_zone_interdite"], p["uuid_parcelle"],
        )
        if p["code_parc"] in existants:
            id_parc = existants[p["code_parc"]]
            rows_update.append(vals + (id_parc,))
            match_updates.append((id_parc, p["id_expl"], p["match"].id))
        else:
            rows_insert.append((p["code_parc"],) + vals)
            match_updates.append((None, p["id_expl"], p["match"].id, p["code_parc"]))

    with connection.cursor() as cur:
        if rows_insert:
            cur.executemany(
                """
                INSERT INTO parcelle_correcte (
                    code_parc, annee_mise_place, geom_parc, superficie_tracee,
                    id_expl, id_mode, id_enqt,
                    surface_utilise, superficie_en_production, superficie_non_en_production,
                    nb_entretiens_par_campagne, provenance_materiel_vegetal, certification,
                    access_service_conseil, service_conseil_utilise,
                    rehabilitation_effectue, superficie_rehabilite,
                    utilisation_engrais, traitement_phytosanitaire,
                    prix_engrais, prix_entretien_parcelle, prix_persticide, prix_materiel_agricole,
                    anarcade_culture_principal, culture_associe,
                    nb_frequence_contractuel, effectif_contractuel, effectif_permanent,
                    salaire_main_oeuvre_permanent, parcelle_zone_interdite, uuid_parcelle
                ) VALUES (
                    %s, %s, ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326), %s,
                    %s, %s, %s,
                    %s, %s, %s,
                    %s, %s, %s,
                    %s, %s,
                    %s, %s,
                    %s, %s,
                    %s, %s, %s, %s,
                    %s, %s,
                    %s, %s, %s,
                    %s, %s, %s
                )
                """,
                rows_insert,
            )

        if rows_update:
            cur.executemany(
                """
                UPDATE parcelle_correcte SET
                    annee_mise_place=%s,
                    geom_parc=ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326),
                    superficie_tracee=%s,
                    id_expl=%s, id_mode=%s, id_enqt=%s,
                    surface_utilise=%s, superficie_en_production=%s, superficie_non_en_production=%s,
                    nb_entretiens_par_campagne=%s, provenance_materiel_vegetal=%s, certification=%s,
                    access_service_conseil=%s, service_conseil_utilise=%s,
                    rehabilitation_effectue=%s, superficie_rehabilite=%s,
                    utilisation_engrais=%s, traitement_phytosanitaire=%s,
                    prix_engrais=%s, prix_entretien_parcelle=%s, prix_persticide=%s, prix_materiel_agricole=%s,
                    anarcade_culture_principal=%s, culture_associe=%s,
                    nb_frequence_contractuel=%s, effectif_contractuel=%s, effectif_permanent=%s,
                    salaire_main_oeuvre_permanent=%s, parcelle_zone_interdite=%s, uuid_parcelle=%s
                WHERE id_parc=%s
                """,
                rows_update,
            )

    # Recharger les id_parc créés pour mettre à jour les matches
    codes_inserts = [r[0] for r in rows_insert]
    nouveaux = dict(
        ParcelleCorrecte.objects.filter(code_parc__in=codes_inserts)
        .values_list("code_parc", "id_parc")
    ) if codes_inserts else {}

    matches_a_maj = []
    for item in match_updates:
        if item[0] is not None:
            id_parc, id_expl, match_id = item
        else:
            _, id_expl, match_id, code_parc = item
            id_parc = nouveaux.get(code_parc)
        if not id_parc:
            continue
        matches_a_maj.append(
            SynchronisationMatch(
                id=match_id,
                id_parc_publie=id_parc,
                id_expl_publie=id_expl,
                statut="publie",
            )
        )

    if matches_a_maj:
        SynchronisationMatch.objects.bulk_update(
            matches_a_maj,
            ["id_parc_publie", "id_expl_publie", "statut"],
            batch_size=500,
        )

    return {
        "crees": len(rows_insert),
        "mis_a_jour": len(rows_update),
        "ignores": ignores,
        "sans_exploitant": sans_expl,
        "erreurs_geometrie": erreurs_geom,
    }

# =====================================================================
# 2. DÉNOMBREMENTS
# =====================================================================
def peupler_denombrements_depuis_excel(lot_excel):
    lignes = list(StagingDenombrementExcel.objects.filter(lot=lot_excel))

    menages = {m.code_men: m.id_men for m in Menage.objects.all() if m.code_men}
    quartiers = {
        (q.lib_quar or "").strip().lower(): q.id_quar
        for q in Quartier.objects.all() if q.lib_quar
    }
    milieux = {
        (m.lib_mil or "").strip().lower(): m.id_milieu
        for m in MilieuResidence.objects.all() if m.lib_mil
    }

    entries, vus = [], set()
    for row in lignes:
        data = row.donnees or {}
        uuid = row.uuid or _val(data, "UUID", "uuid")
        if not uuid or uuid in vus:
            continue
        vus.add(uuid)

        code_men = row.code_menage or _val(data, "Q.15 Numero du menage", "Code menage")
        lib_quar = _val(data, "Q.13 Quartier/Campement")
        lib_mil = _val(data, "Q.14 Milieu de residence")

        entries.append({
            "uuid": uuid,
            "num_questionnaire": row.num_questionnaire or _val(data, "Q.2 Numero du questionnaire"),
            "id_men_id": menages.get(code_men) if code_men else None,
            "id_quar_id": quartiers.get((lib_quar or "").lower()) if lib_quar else None,
            "id_milieu_residence_id": milieux.get((lib_mil or "").lower()) if lib_mil else None,
            "coordonnee_gps": _val(data, "Q.4 Coordonnees GPS"),
            "nom_chef_menage": _val(data, "Q.17 Nom du chef de menage"),
            "prenom_chef_menage": _val(data, "Q.18 Prenom du chef de menage"),
            "contact_chef_menage": _val(data, "Q.19 Contact du chef de menage"),
            "a_exploitant": _val(data, "Q.16 Y a-t-il des exploitants d'anacarde dans le menage ?",
                                 "Q.22 Y a-t-il un representant de l'exploitant ?"),
            "nb_exploitant": _val(data, "Q.20 Nombre d'exploitants d'anacarde"),
            "date_enqt": _val(data, "Q.1 Date de l'enquete"),
            "nom_prenom_enqt": _val(data, "Q.3 Nom et Prenom(s) de l'Enqueteur"),
            "contact_enqt": _val(data, "Q.5 Contact de l'enqueteur"),
            "statut": _val(data, "Statut"),
            "source": _val(data, "Source"),
            "date_creation": _val(data, "Cree le"),
            "secteur_administratif": _val(data, "Q.10 Secteur administratif"),
            "code_men": code_men,
        })

    CHAMPS = [
        "num_questionnaire", "id_men_id", "id_quar_id", "id_milieu_residence_id",
        "coordonnee_gps", "nom_chef_menage", "prenom_chef_menage", "contact_chef_menage",
        "a_exploitant", "nb_exploitant", "date_enqt", "nom_prenom_enqt", "contact_enqt",
        "statut", "source", "date_creation", "secteur_administratif", "code_men",
    ]

    existants = {
        d.uuid: d
        for d in Denombrement.objects.filter(uuid__in=[e["uuid"] for e in entries])
    }

    a_creer, a_maj = [], []
    for e in entries:
        if e["uuid"] in existants:
            obj = existants[e["uuid"]]
            for c in CHAMPS:
                setattr(obj, c, e[c])
            a_maj.append(obj)
        else:
            a_creer.append(Denombrement(uuid=e["uuid"], **{c: e[c] for c in CHAMPS}))

    if a_creer:
        Denombrement.objects.bulk_create(a_creer, batch_size=500)
    if a_maj:
        Denombrement.objects.bulk_update(a_maj, CHAMPS, batch_size=500)

    return {"crees": len(a_creer), "mis_a_jour": len(a_maj), "ignores": len(lignes) - len(entries)}


# =====================================================================
# 4. PIÈCES JUSTIFICATIVES
# =====================================================================
def peupler_pieces_justificatives_depuis_excel(lot_excel):
    lignes = list(StagingExploitantExcel.objects.filter(lot=lot_excel))
    exploitants = {e.code_expl: e.id_expl for e in Exploitant.objects.all() if e.code_expl}

    entries, vus = [], set()
    for row in lignes:
        data = row.donnees or {}
        code_expl = row.code_exploitant or _val(data, "Code exploitant")
        if not code_expl or code_expl in vus:
            continue
        vus.add(code_expl)

        id_expl = exploitants.get(code_expl)
        if not id_expl:
            continue

        type_piece = _val(data, "Q.45 Justificatif d'identite")
        numero_piece = _val(data, "Q.46 Numero du justificatif")
        nb_pieces = _parse_int(_val(data, "Q.49 Nb photo(s) du justificatif"))
        if not type_piece and not numero_piece and nb_pieces is None:
            continue

        entries.append({
            "id_expl_id": id_expl,
            "code_expl": code_expl,
            "type_piece": type_piece,
            "numero_piece": numero_piece,
            "nb_pieces": nb_pieces,
        })

    if not entries:
        return {"crees": 0, "mis_a_jour": 0, "ignores": 0}

    # Remplacement simple par code_expl (évite les doublons)
    codes = [e["code_expl"] for e in entries]
    existants = {
        p.code_expl: p
        for p in PieceJustificatif.objects.filter(code_expl__in=codes)
    }

    a_creer, a_maj = [], []
    champs_maj = ["id_expl_id", "type_piece", "numero_piece", "nb_pieces"]

    for e in entries:
        if e["code_expl"] in existants:
            obj = existants[e["code_expl"]]
            obj.id_expl_id = e["id_expl_id"]
            obj.type_piece = e["type_piece"]
            obj.numero_piece = e["numero_piece"]
            obj.nb_pieces = e["nb_pieces"]
            # ne pas écraser chemin_photo ni date_enregistrement
            a_maj.append(obj)
        else:
            a_creer.append(PieceJustificatif(
                id_expl_id=e["id_expl_id"],
                code_expl=e["code_expl"],
                type_piece=e["type_piece"],
                numero_piece=e["numero_piece"],
                nb_pieces=e["nb_pieces"],
                chemin_photo=None,
            ))

    if a_creer:
        PieceJustificatif.objects.bulk_create(a_creer, batch_size=500)
    if a_maj:
        PieceJustificatif.objects.bulk_update(a_maj, champs_maj, batch_size=500)

    return {"crees": len(a_creer), "mis_a_jour": len(a_maj)}


# =====================================================================
# 6. PARCELLE_INFO
# =====================================================================
def peupler_parcelles_info_depuis_correctes(lot_sig, lot_excel):
    ids_parc = list(
        SynchronisationMatch.objects.filter(
            lot_sig=lot_sig,
            lot_excel=lot_excel,
            statut="publie",
            id_parc_publie__isnull=False,
        ).values_list("id_parc_publie", flat=True)
    )
    if not ids_parc:
        return {"crees": 0, "mis_a_jour": 0}

    parcelles = list(ParcelleCorrecte.objects.filter(id_parc__in=ids_parc))
    existants = {
        pi.code_parcel: pi
        for pi in ParcelleInfo.objects.filter(
            code_parcel__in=[p.code_parc for p in parcelles]
        )
    }

    CHAMPS = [
        "annee_mise_place", "superficie_tracee", "id_expl_id", "id_mode_id", "id_enqt_id",
        "surface_utilise", "superficie_mise_en_jachere", "superficie_en_production",
        "superficie_non_en_production", "nb_entretiens_par_campagne",
        "provenance_materiel_vegetal", "certification", "access_service_conseil",
        "service_conseil_utilise", "rehabilitation_effectue", "superficie_rehabilite",
        "utilisation_engrais", "traitement_phytosanitaire",
        "prix_engrais", "prix_entretien_parcelle", "prix_persticide", "prix_materiel_agricole",
        "anarcade_culture_principal", "culture_associe",
        "nb_frequence_contractuel", "effectif_contractuel", "effectif_permanent",
        "salaire_main_oeuvre_permanent", "parcelle_zone_interdite", "frequence_permanent",
    ]

    a_creer, a_maj = [], []
    for pc in parcelles:
        data = {
            "annee_mise_place": pc.annee_mise_place,
            "superficie_tracee": pc.superficie_tracee,
            "id_expl_id": pc.id_expl_id,
            "id_mode_id": pc.id_mode_id,
            "id_enqt_id": pc.id_enqt_id,
            "surface_utilise": pc.surface_utilise,
            "superficie_mise_en_jachere": getattr(pc, "surface_mis_en_jachere", None),
            "superficie_en_production": pc.superficie_en_production,
            "superficie_non_en_production": pc.superficie_non_en_production,
            "nb_entretiens_par_campagne": pc.nb_entretiens_par_campagne,
            "provenance_materiel_vegetal": pc.provenance_materiel_vegetal,
            "certification": pc.certification,
            "access_service_conseil": pc.access_service_conseil,
            "service_conseil_utilise": pc.service_conseil_utilise,
            "rehabilitation_effectue": pc.rehabilitation_effectue,
            "superficie_rehabilite": pc.superficie_rehabilite,
            "utilisation_engrais": pc.utilisation_engrais,
            "traitement_phytosanitaire": pc.traitement_phytosanitaire,
            "prix_engrais": pc.prix_engrais,
            "prix_entretien_parcelle": pc.prix_entretien_parcelle,
            "prix_persticide": pc.prix_persticide,
            "prix_materiel_agricole": pc.prix_materiel_agricole,
            "anarcade_culture_principal": pc.anarcade_culture_principal,
            "culture_associe": pc.culture_associe,
            "nb_frequence_contractuel": pc.nb_frequence_contractuel,
            "effectif_contractuel": pc.effectif_contractuel,
            "effectif_permanent": pc.effectif_permanent,
            "salaire_main_oeuvre_permanent": pc.salaire_main_oeuvre_permanent,
            "parcelle_zone_interdite": pc.parcelle_zone_interdite,
            "frequence_permanent": getattr(pc, "uuid_parcelle", None),
        }
        if pc.code_parc in existants:
            obj = existants[pc.code_parc]
            for c in CHAMPS:
                setattr(obj, c, data[c])
            a_maj.append(obj)
        else:
            a_creer.append(ParcelleInfo(code_parcel=pc.code_parc, **data))

    if a_creer:
        ParcelleInfo.objects.bulk_create(a_creer, batch_size=500)
    if a_maj:
        ParcelleInfo.objects.bulk_update(a_maj, CHAMPS, batch_size=500)

    return {"crees": len(a_creer), "mis_a_jour": len(a_maj)}


# =====================================================================
# 7. ENQUÊTES
# =====================================================================
def peupler_enquetes_depuis_excel(lot_excel):
    staging_expl = list(StagingExploitantExcel.objects.filter(lot=lot_excel))

    exploitants = {e.code_expl: e.id_expl for e in Exploitant.objects.all() if e.code_expl}
    enqueteurs = {
        (e.code_enqt or "").strip(): e.id_enqt
        for e in Enqueteur.objects.all() if e.code_enqt
    }

    # Dernier dénombrement par code_men
    denoms = {}
    for d in Denombrement.objects.exclude(code_men__isnull=True).order_by("id_denomb"):
        denoms[d.code_men] = d

    existants_quest = set(
        Enquete.objects.exclude(num_questionnaire__isnull=True)
        .values_list("num_questionnaire", flat=True)
    )

    a_creer, vus = [], set()
    ignores = 0

    for row in staging_expl:
        data = row.donnees or {}
        code_expl = row.code_exploitant or _val(data, "Code exploitant", "Q.15 Numero exploitant")
        code_enqt = _val(data, "Q.3 Code de l'enqueteur", "code_enqt")
        if not code_expl or not code_enqt:
            ignores += 1
            continue

        id_expl = exploitants.get(code_expl)
        id_enqt = enqueteurs.get(code_enqt.strip())
        if not id_expl or not id_enqt:
            ignores += 1
            continue

        code_men = row.code_menage or _val(data, "Q.14 Numero du menage", "Code menage")
        den = denoms.get(code_men) if code_men else None
        num_quest = den.num_questionnaire if den else None
        date_enq = _parse_date(den.date_enqt) if den else None

        key = (id_expl, id_enqt, num_quest or "")
        if key in vus:
            ignores += 1
            continue
        vus.add(key)

        if num_quest and num_quest in existants_quest:
            ignores += 1
            continue

        a_creer.append(Enquete(
            date_enq=date_enq,
            id_enqt_id=id_enqt,
            id_expl_id=id_expl,
            num_questionnaire=num_quest,
        ))
        if num_quest:
            existants_quest.add(num_quest)

    if a_creer:
        Enquete.objects.bulk_create(a_creer, batch_size=500)

    return {"crees": len(a_creer), "ignores": ignores}
# =====================================================================
# 1. MÉNAGES
# =====================================================================
def peupler_menages_depuis_excel(lot_excel):
    denombrements = list(StagingDenombrementExcel.objects.filter(lot=lot_excel))
    exploitants = list(StagingExploitantExcel.objects.filter(lot=lot_excel))

    expl_par_menage = {}
    for ex in exploitants:
        data = ex.donnees or {}
        code_men = ex.code_menage or _val(data, "Q.14 Numero du menage", "Code menage", "code_menage")
        if code_men and code_men not in expl_par_menage:
            expl_par_menage[code_men] = data

    quartiers = {
        (q.lib_quar or "").strip().lower(): q.id_quar
        for q in Quartier.objects.all()
        if q.lib_quar
    }

    entries = []
    vus = set()
    sans_quartier = 0
    for den in denombrements:
        d = den.donnees or {}
        code_men = den.code_menage or _val(d, "Q.15 Numero du menage", "Code menage", "code_menage")
        if not code_men or code_men in vus:
            continue
        vus.add(code_men)

        lib_quar = _val(d, "Q.13 Quartier/Campement", "Quartier/Campement")
        id_quar = quartiers.get((lib_quar or "").lower()) if lib_quar else None
        if not id_quar:
            sans_quartier += 1
            continue

        ex = expl_par_menage.get(code_men, {})
        entries.append({
            "code_men": code_men,
            "nom_chef": _val(d, "Q.17 Nom du chef de menage"),
            "pren_chef": _val(d, "Q.18 Prenom du chef de menage"),
            "cont_chef": _val(d, "Q.19 Contact du chef de menage"),
            "nb_enfant": _val(ex, "Q.53 Nb enfants"),
            "nb_femme": _val(ex, "Q.56 Nb femmes dans le menage"),
            "id_quar_id": id_quar,
            "nb_personne_en_charge": _val(ex, "Q.55 Nb personnes a charge"),
            "nb_personne_menage": _val(ex, "Q.52 Nb personnes du menage"),
            "nb_enfant_scolarise": _val(ex, "Q.54 Nb enfants scolarises"),
            "type_batiment": _val(ex, "Q.57 Types de batiment"),
            "materiaux_principal_murs": _val(ex, "Q.58 Materiau principal des murs"),
            "materiaux_principal_toit": _val(ex, "Q.59 Materiau principal du toit"),
            "type_sanitaire": _val(ex, "Q.60 Type de sanitaire"),
            "source_combustible": _val(ex, "Q.61 Source de combustible"),
            "source_eclairage": _val(ex, "Q.62 Source d'eclairage"),
            "source_eau": _val(ex, "Q.63 Source d'eau"),
            "nb_exploitant": _val(d, "Q.20 Nombre d'exploitants d'anacarde"),
            "a_exploitant_anarcade": _val(d, "Q.16 Y a-t-il des exploitants d'anacarde dans le menage ?"),
            "distance_infr_sante": _val(ex, "Q.73 Distance sante (km)"),
            "distance_etabl_scol": _val(ex, "Q.77 Distances aux etablissements"),
        })

    CHAMPS = [
        "nom_chef", "pren_chef", "cont_chef", "nb_enfant", "nb_femme", "id_quar_id",
        "nb_personne_en_charge", "nb_personne_menage", "nb_enfant_scolarise",
        "type_batiment", "materiaux_principal_murs", "materiaux_principal_toit",
        "type_sanitaire", "source_combustible", "source_eclairage", "source_eau",
        "nb_exploitant", "a_exploitant_anarcade", "distance_infr_sante", "distance_etabl_scol",
    ]

    existants = {
        m.code_men: m
        for m in Menage.objects.filter(code_men__in=[e["code_men"] for e in entries])
    }

    a_creer, a_maj = [], []
    for e in entries:
        if e["code_men"] in existants:
            obj = existants[e["code_men"]]
            for c in CHAMPS:
                setattr(obj, c, e[c])
            a_maj.append(obj)
        else:
            a_creer.append(Menage(code_men=e["code_men"], **{c: e[c] for c in CHAMPS}))

    if a_creer:
        Menage.objects.bulk_create(a_creer, batch_size=500)
    if a_maj:
        Menage.objects.bulk_update(a_maj, CHAMPS, batch_size=500)

    return {
        "crees": len(a_creer),
        "mis_a_jour": len(a_maj),
        "sans_quartier": sans_quartier,
        "total_uniques": len(vus),
    }


# =====================================================================
# 8. Georeferencement
# =====================================================================
def peupler_georeferencements_depuis_excel(lot_excel: ImportExcelLot) -> dict:
    """
    INSERT georeferencement (date_geor, id_parc)
    depuis staging parcelles + parcelle_correcte.code_parc
    """
    lignes = list(StagingParcelleExcel.objects.filter(lot=lot_excel))

    # code_parc → id_parc
    parcelles = {
        pc.code_parc: pc.id_parc
        for pc in ParcelleCorrecte.objects.exclude(code_parc__isnull=True)
        if pc.code_parc
    }

    # Éviter les doublons (même parcelle + même date)
    existants = set(
        Georeferencement.objects.values_list("id_parc_id", "date_geor")
    )

    a_creer = []
    vus = set()  # (id_parc, date_geor) dans ce lot
    ignores = 0

    for row in lignes:
        data = row.donnees or {}

        code_parc = _val(
            data,
            "Q.120 Numero exploitation (parcelle)",
            "code_parc",
            "Code parcelle",
        )
        if not code_parc:
            ignores += 1
            continue

        id_parc = parcelles.get(code_parc)
        if not id_parc:
            ignores += 1
            continue

        date_brute = _val(data, "Date de cloture du georeferencement")
        date_geor = _parse_date(date_brute)
        if not date_geor:
            ignores += 1
            continue

        key = (id_parc, date_geor)
        if key in vus or key in existants:
            ignores += 1
            continue
        vus.add(key)

        a_creer.append(
            Georeferencement(
                date_geor=date_geor,
                id_parc_id=id_parc,
            )
        )

    if a_creer:
        Georeferencement.objects.bulk_create(a_creer, batch_size=500)

    return {
        "crees": len(a_creer),
        "ignores": ignores,
    }

# =====================================================================
# PUBLICATION ORCHESTRÉE
# =====================================================================
@api_view(["POST"])
def synchroniser_publier(request):
    id_lot_sig = request.data.get("id_lot_sig")
    id_lot_excel = request.data.get("id_lot_excel")

    if not id_lot_sig or not id_lot_excel:
        return Response({"detail": "id_lot_sig et id_lot_excel sont obligatoires."}, status=400)

    try:
        lot_sig = ImportLot.objects.get(pk=id_lot_sig)
        lot_excel = ImportExcelLot.objects.get(pk=id_lot_excel)
    except (ImportLot.DoesNotExist, ImportExcelLot.DoesNotExist):
        return Response({"detail": "Lot SIG ou Excel introuvable."}, status=404)

    if lot_excel.statut != "synchronise":
        return Response({"detail": "Le lot Excel doit être synchronisé avant publication."}, status=409)

    try:
        with transaction.atomic():

        # --- Référentiels (append-only) ---
            bilan_zones = peupler_zones_denombrement_depuis_excel(lot_excel)
            bilan_locs = peupler_localites_depuis_excel(lot_excel)
            bilan_niv = peupler_niveaux_instruction_depuis_excel(lot_excel)
            bilan_modes = peupler_modes_faire_valoir_depuis_excel(lot_excel)
            bilan_quar = peupler_quartiers_depuis_excel(lot_excel)

        #---------------- Metiers
            bilan_men = peupler_menages_depuis_excel(lot_excel)
            bilan_den = peupler_denombrements_depuis_excel(lot_excel)
            bilan_expl = peupler_exploitants_depuis_excel(lot_excel)
            bilan_pieces = peupler_pieces_justificatives_depuis_excel(lot_excel)
            bilan_parc = peupler_parcelles_depuis_matches(lot_sig, lot_excel)
            bilan_geor = peupler_georeferencements_depuis_excel(lot_excel)
            bilan_info = peupler_parcelles_info_depuis_correctes(lot_sig, lot_excel)
            bilan_enq = peupler_enquetes_depuis_excel(lot_excel)

            now = timezone.now()
            lot_excel.statut = "publie"
            lot_excel.publie_le = now
            lot_excel.save(update_fields=["statut", "publie_le"])

            lot_sig.statut = "publie"
            lot_sig.publie_le = now
            lot_sig.save(update_fields=["statut", "publie_le"])

            journaliser(
                request,
                action="publication apres synchronisation",
                cible=f"SIG#{lot_sig.id}+Excel#{lot_excel.id}",
                detail=(
                    f"men={bilan_men}; den={bilan_den}; expl={bilan_expl}; "
                    f"pieces={bilan_pieces}; parc={bilan_parc}; "
                    f"info={bilan_info}; enq={bilan_enq}"
                ),
            )

        return Response({
            "ok": True,
            "message": "Insertion réussie.",
            "referentiels": {
                "zones_denombrement": bilan_zones,
                "localites": bilan_locs,
                "niveaux_instruction": bilan_niv,
                "modes_faire_valoir": bilan_modes,
                "quartiers": bilan_quar,
                },
            "menages": bilan_men,
            "denombrements": bilan_den,
            "exploitants": bilan_expl,
            "pieces_justificatifs": bilan_pieces,
            "parcelles": bilan_parc,
            "georeferencements": bilan_geor,
            "parcelles_info": bilan_info,
            "enquetes": bilan_enq,
        })

    except Exception as e:
        journaliser(
            request,
            action="publication_synchronisation_echec",
            cible=f"SIG#{id_lot_sig}+Excel#{id_lot_excel}",
            detail=str(e)[:500],
        )
        return Response(
            {"ok": False, "detail": f"Échec de la publication : {str(e)[:300]}", "erreur": str(e)[:500]},
            status=500,
        )

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".JPG", ".JPEG", ".PNG"}

PREFIXES = ("photo_", "photo-", "img_", "img-", "id_", "id-")
PREFIXES = (
    "photo_", "photo-", "img_", "img-", "id_", "id-",
    "piece_", "piece-", "cni_", "cni-", "justif_", "justif-", "scan_", "scan-",
)


def _normaliser_code_et_index(filename: str, parent_dir: str | None = None):
    """
    Retourne (code_expl|None, index:int).
    """
    name = Path(filename).name
    stem = Path(name).stem.strip()
    if not stem and parent_dir:
        stem = parent_dir
    if not stem:
        return None, 1

    low = stem.lower()
    for p in PREFIXES:
        if low.startswith(p):
            stem = stem[len(p):]
            low = stem.lower()
            break
    stem = stem.strip().replace(" ", "")

    idx = 1
    m_idx = re.search(r"(?:_|\-|\()(\d+)\)?\s*$", stem)
    if m_idx:
        idx = int(m_idx.group(1))
        stem = stem[: m_idx.start()].rstrip("_- ")

    # dossier ZIP = code possible
    if parent_dir and re.match(r"^\d+$", stem):
        code = parent_dir.strip().upper().replace(" ", "")
        try:
            idx = int(stem)
        except ValueError:
            pass
        return (code or None), idx

    m = re.match(r"^([A-Za-z0-9\-_]+)", stem)
    code = (m.group(1) if m else stem).strip().upper()
    return (code or None), max(1, idx)


def _lister_images(uploaded_file):
    name = uploaded_file.name or ""
    ext = Path(name).suffix.lower()
    out = []

    if ext == ".zip":
        with zipfile.ZipFile(uploaded_file, "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                p = Path(info.filename)
                if p.suffix.lower() not in IMAGE_EXTS:
                    continue
                if p.name.startswith("._") or "__MACOSX" in p.parts:
                    continue
                parent = p.parent.name if p.parent and p.parent.name not in (".", "") else None
                code, idx = _normaliser_code_et_index(p.name, parent)
                out.append({
                    "nom_fichier": p.name,
                    "code_candidat": code,
                    "index": idx,
                    "content": zf.read(info),
                })
    elif ext in IMAGE_EXTS:
        code, idx = _normaliser_code_et_index(name, None)
        out.append({
            "nom_fichier": Path(name).name,
            "code_candidat": code,
            "index": idx,
            "content": uploaded_file.read(),
        })
    else:
        raise ValueError("Format non supporté. Image (jpg/png) ou fichier ZIP.")

    return out


def _tmp_root(token: str) -> Path:
    return Path(tempfile.gettempdir()) / "geoportail_pieces" / token


@api_view(["POST"])
@permission_classes([droit_ecriture("importer")])
def pieces_analyser(request):
    f = request.FILES.get("fichier")
    if not f:
        return Response({"detail": "Aucun fichier envoyé."}, status=400)

    try:
        images = _lister_images(f)
    except ValueError as e:
        return Response({"detail": str(e)}, status=400)
    except zipfile.BadZipFile:
        return Response({"detail": "Fichier ZIP illisible."}, status=400)

    if not images:
        return Response({"detail": "Aucune image trouvée."}, status=400)

    codes = {im["code_candidat"] for im in images if im["code_candidat"]}
    exploitants = {}
    if codes:
        q = Q()
        for c in codes:
            q |= Q(code_expl__iexact=c)
        for e in Exploitant.objects.filter(q):
            exploitants[(e.code_expl or "").strip().upper()] = e

    pieces_by_code = {}
    if codes:
        for p in PieceJustificatif.objects.filter(code_expl__in=list(codes)):
            pieces_by_code[(p.code_expl or "").strip().upper()] = p

    # Regrouper par code
    by_code = {}
    non_matches = []
    ignores = []

    for im in images:
        code = im["code_candidat"]
        if not code:
            non_matches.append({
                "nom_fichier": im["nom_fichier"],
                "code_candidat": None,
                "raison": "Code non déductible",
            })
            continue
        expl = exploitants.get(code)
        if not expl:
            non_matches.append({
                "nom_fichier": im["nom_fichier"],
                "code_candidat": code,
                "raison": "Aucun exploitant avec ce code en base",
            })
            continue
        by_code.setdefault(code, []).append(im)

    if not by_code:
        return Response({
            "detail": (
                "Aucun exploitant correspondant en base pour les fichiers sélectionnés. "
                "Vérifiez les noms de fichiers ou publiez d’abord les données Excel."
            ),
            "token": None,
            "groupes": [],
            "non_matches": non_matches,
            "ignores": ignores,
            "total_exploitants": 0,
            "total_fichiers": 0,
        })

    token = f"j{request.user.id}_{int(timezone.now().timestamp() * 1000)}"
    tmp_dir = _tmp_root(token)
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir, ignore_errors=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    groupes = []
    manifest = []
    total_fichiers = 0

    for code, files in by_code.items():
        expl = exploitants[code]
        piece = pieces_by_code.get(code)
        # dédoublonner par index (dernier gagne)
        by_idx = {}
        for im in files:
            by_idx[im["index"]] = im
        ordered = [by_idx[k] for k in sorted(by_idx.keys())]

        fichiers_meta = []
        for order, im in enumerate(ordered, start=1):
            ext = Path(im["nom_fichier"]).suffix.lower() or ".jpg"
            if ext not in IMAGE_EXTS:
                ext = ".jpg"
            rel_tmp = f"{code}_{order}{ext}"
            path = tmp_dir / rel_tmp
            path.write_bytes(im["content"])
            total_fichiers += 1
            mime = "image/png" if ext == ".png" else "image/jpeg"
            fichiers_meta.append({
                "order": order,
                "nom_fichier": im["nom_fichier"],
                "tmp_name": rel_tmp,
                "mime": mime,
                "content_b64": base64.b64encode(im["content"]).decode("ascii")
                if order <= 3 else None,  # aperçu limité
            })
            manifest.append({
                "code_expl": code,
                "id_expl": expl.id_expl,
                "order": order,
                "tmp_path": str(path),
                "ext": ext,
            })

        deja = bool(piece and piece.chemin_photo and str(piece.chemin_photo).strip())
        groupes.append({
            "code_expl": expl.code_expl,
            "id_expl": expl.id_expl,
            "nom": expl.nom_expl or "",
            "prenom": expl.pren_expl or "",
            "type_piece": piece.type_piece if piece else None,
            "numero_piece": piece.numero_piece if piece else None,
            "nb_pieces_attendu": piece.nb_pieces if piece else None,
            "nb_fichiers_recus": len(fichiers_meta),
            "chemin_photo_existant": deja,
            "fichiers": fichiers_meta,
        })

    (tmp_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
    )

    journaliser(
        request,
        action="pieces_analyse",
        cible=token,
        detail=f"{len(groupes)} exploitant(s), {total_fichiers} fichier(s), {len(non_matches)} non matché(s)",
    )

    return Response({
        "token": token,
        "groupes": groupes,
        "non_matches": non_matches,
        "ignores": ignores,
        "total_exploitants": len(groupes),
        "total_fichiers": total_fichiers,
    })


@api_view(["POST"])
@permission_classes([droit_ecriture("importer")])
def pieces_enregistrer(request):
    token = request.data.get("token")
    remplacer = bool(request.data.get("remplacer", False))

    if not token or not re.match(r"^j\d+_\d+$", str(token)):
        return Response({"detail": "Token invalide."}, status=400)

    tmp_dir = _tmp_root(str(token))
    manifest_path = tmp_dir / "manifest.json"
    if not manifest_path.exists():
        return Response({"detail": "Session expirée. Réanalysez le fichier."}, status=400)

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    rel_root = getattr(settings, "PIECES_DIR", "pieces")

    # Regrouper par code_expl
    by_code = {}
    for m in manifest:
        by_code.setdefault(m["code_expl"], []).append(m)

    crees = ignores = erreurs = 0
    details_err = []

    for code, items in by_code.items():
        try:
            items = sorted(items, key=lambda x: x["order"])
            expl = Exploitant.objects.filter(pk=items[0]["id_expl"]).first()
            if not expl:
                ignores += 1
                continue

            piece = PieceJustificatif.objects.filter(code_expl__iexact=code).first()
            if piece and piece.chemin_photo and str(piece.chemin_photo).strip() and not remplacer:
                ignores += 1
                continue

            chemins = []
            dest_dir = Path(settings.MEDIA_ROOT) / rel_root / code
            dest_dir.mkdir(parents=True, exist_ok=True)

            for it in items:
                src = Path(it["tmp_path"])
                if not src.exists():
                    continue
                ext = it.get("ext") or ".jpg"
                rel = f"{rel_root}/{code}/{it['order']}{ext}".replace("\\", "/")
                abs_path = Path(settings.MEDIA_ROOT) / rel
                abs_path.write_bytes(src.read_bytes())
                chemins.append(rel)

            if not chemins:
                erreurs += 1
                details_err.append(code)
                continue

            chemin_photo = ";".join(chemins)
            nb = len(chemins)

            if piece:
                piece.chemin_photo = chemin_photo
                piece.date_enregistrement = timezone.now()
                # nb_pieces : on garde Q.49 s'il existe, sinon nb réel
                if piece.nb_pieces is None:
                    piece.nb_pieces = nb
                piece.id_expl = expl
                piece.code_expl = expl.code_expl
                piece.save()
            else:
                PieceJustificatif.objects.create(
                    id_expl=expl,
                    code_expl=expl.code_expl,
                    chemin_photo=chemin_photo,
                    nb_pieces=nb,
                    date_enregistrement=timezone.now(),
                )
            crees += 1
        except Exception as e:
            erreurs += 1
            details_err.append(f"{code}: {e}")

    shutil.rmtree(tmp_dir, ignore_errors=True)

    journaliser(
        request,
        action="pieces_enregistrement",
        cible=str(token),
        detail=f"{crees} exploitant(s), {ignores} ignoré(s), {erreurs} erreur(s)",
    )

    return Response({
        "ok": True,
        "message": "Import des pièces terminé.",
        "enregistres": crees,
        "ignores": ignores,
        "erreurs": erreurs,
        "details_erreurs": details_err[:20],
    })


def normaliser_code_depuis_nom(filename: str) -> str | None:
    """Déduit un code_expl candidat depuis le nom de fichier."""
    base = Path(filename).name
    stem = Path(base).stem.strip()
    if not stem:
        return None
    low = stem.lower()
    for p in PREFIXES:
        if low.startswith(p):
            stem = stem[len(p):]
            break
    stem = stem.strip().replace(" ", "")
    # garde la partie utile type code
    m = re.match(r"^([A-Za-z0-9\-_]+)", stem)
    code = (m.group(1) if m else stem).strip()
    return code.upper() if code else None


def lister_images_depuis_upload(uploaded_file):
    """
    Retourne une liste de dicts :
    { "nom_fichier", "code_candidat", "content" (bytes) }
    """
    name = uploaded_file.name or ""
    ext = Path(name).suffix.lower()
    result = []

    if ext == ".zip":
        with zipfile.ZipFile(uploaded_file, "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                p = Path(info.filename)
                if p.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
                    continue
                # ignore métadonnées macOS
                if p.name.startswith("._") or "__MACOSX" in p.parts:
                    continue
                data = zf.read(info)
                result.append({
                    "nom_fichier": p.name,
                    "code_candidat": normaliser_code_depuis_nom(p.name),
                    "content": data,
                })
    elif ext in {".jpg", ".jpeg", ".png"}:
        content = uploaded_file.read()
        result.append({
            "nom_fichier": Path(name).name,
            "code_candidat": normaliser_code_depuis_nom(name),
            "content": content,
        })
    else:
        raise ValueError("Format non supporté. Utilisez une image (jpg/png) ou un fichier ZIP.")

    return result


@api_view(["POST"])
@permission_classes([droit_ecriture("importer")])  # ou un droit dédié
def photos_analyser(request):
    f = request.FILES.get("fichier")
    if not f:
        return Response({"detail": "Aucun fichier envoyé."}, status=400)

    try:
        images = lister_images_depuis_upload(f)
    except ValueError as e:
        return Response({"detail": str(e)}, status=400)
    except zipfile.BadZipFile:
        return Response({"detail": "Fichier ZIP illisible."}, status=400)

    if not images:
        return Response({"detail": "Aucune image trouvée dans le fichier."}, status=400)

    codes = {im["code_candidat"] for im in images if im["code_candidat"]}
    exploitants = {
        (e.code_expl or "").strip().upper(): e
        for e in Exploitant.objects.filter(code_expl__in=codes)
    }
    # aussi charger par code exact si casse différente en base
    if not exploitants and codes:
        from django.db.models import Q
        q = Q()
        for c in codes:
            q |= Q(code_expl__iexact=c)
        for e in Exploitant.objects.filter(q):
            exploitants[(e.code_expl or "").strip().upper()] = e

    matches = []
    non_matches = []
    ignores = []
    vus_codes = set()

    # stock temporaire pour prévisualisation (session / cache simple par token)
    # Ici : on renvoie les métadonnées ; le contenu sera renvoyé en base64 pour les 5 premières
    import base64

    for im in images:
        code = im["code_candidat"]
        if not code:
            non_matches.append({
                "nom_fichier": im["nom_fichier"],
                "code_candidat": None,
                "raison": "Code non déductible du nom de fichier",
            })
            continue

        if code in vus_codes:
            ignores.append({
                "nom_fichier": im["nom_fichier"],
                "code_candidat": code,
                "raison": "Doublon dans le lot (même code)",
            })
            continue
        vus_codes.add(code)

        expl = exploitants.get(code)
        if not expl:
            non_matches.append({
                "nom_fichier": im["nom_fichier"],
                "code_candidat": code,
                "raison": "Aucun exploitant avec ce code en base",
            })
            continue

        deja = bool(expl.lien_photo and str(expl.lien_photo).strip())
        item = {
            "nom_fichier": im["nom_fichier"],
            "code_expl": expl.code_expl,
            "id_expl": expl.id_expl,
            "nom": expl.nom_expl,
            "prenom": expl.pren_expl,
            "lien_photo_existant": deja,
            "content_b64": None,
        }
        matches.append((item, im["content"]))

    if not matches and not non_matches:
        return Response({
            "detail": "Aucune image exploitable.",
        }, status=400)

    if not matches:
        return Response({
            "detail": (
                "Aucun exploitant correspondant en base pour les fichiers sélectionnés. "
                "Vérifiez les noms de fichiers (code exploitant) ou publiez d’abord les données Excel."
            ),
            "matches": [],
            "non_matches": non_matches,
            "ignores": ignores,
        }, status=200)

    # Prévisualisation : 5 premières en base64
    preview = []
    matches_out = []
    for i, (item, content) in enumerate(matches):
        out = {k: v for k, v in item.items() if k != "content_b64"}
        if i < 5:
            out["content_b64"] = base64.b64encode(content).decode("ascii")
            out["mime"] = "image/jpeg" if item["nom_fichier"].lower().endswith((".jpg", ".jpeg")) else "image/png"
            preview.append(out)
        matches_out.append(out)

    # Stocker le binaire en cache serveur pour l'étape enregistrer
    # Clé simple : token + fichiers sur disque temp
    token = f"photos_{request.user.id}_{timezone.now().timestamp()}"
    tmp_dir = Path(tempfile.gettempdir()) / "geoportail_photos" / token
    tmp_dir.mkdir(parents=True, exist_ok=True)
    manifest = []
    for item, content in matches:
        safe = f"{item['code_expl']}{Path(item['nom_fichier']).suffix.lower() or '.jpg'}"
        path = tmp_dir / safe
        path.write_bytes(content)
        manifest.append({
            "id_expl": item["id_expl"],
            "code_expl": item["code_expl"],
            "nom_fichier": item["nom_fichier"],
            "tmp_path": str(path),
            "lien_photo_existant": item["lien_photo_existant"],
        })
    (tmp_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    journaliser(
        request,
        action="photos_analyse",
        cible=token,
        detail=f"{len(matches_out)} match(s), {len(non_matches)} non matché(s), {len(ignores)} ignoré(s)",
    )

    return Response({
        "token": token,
        "matches": matches_out,
        "preview": preview,
        "non_matches": non_matches,
        "ignores": ignores,
        "total_matches": len(matches_out),
    })

@api_view(["POST"])
@permission_classes([droit_ecriture("importer")])
def photos_enregistrer(request):
    token = request.data.get("token")
    remplacer = bool(request.data.get("remplacer", False))
    # optionnel : liste d'id_expl à enregistrer (sous-ensemble)
    ids_filtre = request.data.get("id_expls")  # null = tous les matchs du token

    if not token or ".." in str(token) or "/" in str(token):
        return Response({"detail": "Token invalide."}, status=400)

    tmp_dir = Path(tempfile.gettempdir()) / "geoportail_photos" / token
    manifest_path = tmp_dir / "manifest.json"
    if not manifest_path.exists():
        return Response({"detail": "Session d’import expirée. Réanalysez le fichier."}, status=400)

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if ids_filtre is not None:
        ids_set = set(ids_filtre)
        manifest = [m for m in manifest if m["id_expl"] in ids_set]

    dest_dir = Path(settings.MEDIA_ROOT) / getattr(settings, "PHOTOS_EXPLOITANTS_DIR", "photos/exploitants")
    dest_dir.mkdir(parents=True, exist_ok=True)

    crees, ignores, erreurs = 0, 0, 0
    details_err = []

    for m in manifest:
        try:
            expl = Exploitant.objects.filter(pk=m["id_expl"]).first()
            if not expl:
                ignores += 1
                continue
            if expl.lien_photo and str(expl.lien_photo).strip() and not remplacer:
                ignores += 1
                continue

            src = Path(m["tmp_path"])
            if not src.exists():
                erreurs += 1
                details_err.append(m["code_expl"])
                continue

            ext = src.suffix.lower() or ".jpg"
            rel = f"{getattr(settings, 'PHOTOS_EXPLOITANTS_DIR', 'photos/exploitants')}/{m['code_expl']}{ext}"
            abs_path = Path(settings.MEDIA_ROOT) / rel
            abs_path.parent.mkdir(parents=True, exist_ok=True)
            abs_path.write_bytes(src.read_bytes())

            expl.lien_photo = rel.replace("\\", "/")
            expl.save(update_fields=["lien_photo"])
            crees += 1
        except Exception as e:
            erreurs += 1
            details_err.append(f"{m.get('code_expl')}: {e}")

    # Nettoyage temp
    try:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    except Exception:
        pass

    journaliser(
        request,
        action="photos_enregistrement",
        cible=token,
        detail=f"{crees} enregistrée(s), {ignores} ignorée(s), {erreurs} erreur(s)",
    )

    return Response({
        "ok": True,
        "message": "Import photos terminé.",
        "enregistres": crees,
        "ignores": ignores,
        "erreurs": erreurs,
        "details_erreurs": details_err[:20],
    })

def _chemins_photos(valeur):
    """'a.jpg;b.jpg' ou 'a.jpg,b.jpg' → ['a.jpg', 'b.jpg']."""
    return [c.strip() for c in re.split(r"[;,]", valeur or "") if c.strip()]

@api_view(['GET'])
def parcelles_count(request):
        count = ParcelleCorrecte.objects.count()
        return Response({"total": count})
