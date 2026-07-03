from sqlmodel import Session, text

from hogar_confianza.database.models import ProviderDB

PROVIDERS_SEED_DATA = [
    # --- PLOMERÍA ---
    dict(id="PROV-001", name="Juan Pérez", service="plomeria", rating=4.5, verified=True,
         zip_codes=["06600", "06700", "06500", "06400", "06140"], phone="+525512345678",
         years_experience=8, has_insurance=True, completed_jobs=342, trust_score=4.7,
         lat=19.419, lng=-99.163, service_area_km=10.0, address_formatted="Col. Roma Norte, CDMX"),
    dict(id="PROV-009", name="Miguel Ángel Ramírez", service="plomeria", rating=4.6, verified=True,
         zip_codes=["03100", "03020", "06800", "06600"], phone="+525512345686",
         years_experience=14, has_insurance=True, completed_jobs=512, trust_score=4.8,
         lat=19.386, lng=-99.169, service_area_km=8.0, address_formatted="Col. Del Valle Centro, CDMX"),

    # --- ELECTRICIDAD ---
    dict(id="PROV-002", name="María García", service="electricidad", rating=4.8, verified=True,
         zip_codes=["06600", "03100", "06800", "03020"], phone="+525512345679",
         years_experience=12, has_insurance=True, completed_jobs=567, trust_score=4.9,
         lat=19.386, lng=-99.169, service_area_km=8.0, address_formatted="Col. Del Valle Centro, CDMX"),
    dict(id="PROV-010", name="Fernando Torres", service="electricidad", rating=4.3, verified=True,
         zip_codes=["06140", "06700", "06600", "06500"], phone="+525512345687",
         years_experience=6, has_insurance=True, completed_jobs=215, trust_score=4.1,
         lat=19.413, lng=-99.176, service_area_km=6.0, address_formatted="Col. Condesa, CDMX"),

    # --- PINTURA ---
    dict(id="PROV-003", name="Carlos López", service="pintura", rating=4.2, verified=True,
         zip_codes=["06700", "06140", "06600", "06500"], phone="+525512345680",
         years_experience=5, has_insurance=False, completed_jobs=189, trust_score=3.8,
         lat=19.413, lng=-99.176, service_area_km=6.0, address_formatted="Col. Condesa, CDMX"),
    dict(id="PROV-011", name="Sofía Mendoza", service="pintura", rating=4.5, verified=True,
         zip_codes=["03020", "03100", "06800", "06600"], phone="+525512345688",
         years_experience=9, has_insurance=True, completed_jobs=310, trust_score=4.3,
         lat=19.396, lng=-99.143, service_area_km=7.0, address_formatted="Col. Narvarte, CDMX"),

    # --- LIMPIEZA ---
    dict(id="PROV-004", name="Ana Martínez", service="limpieza", rating=4.6, verified=True,
         zip_codes=["06600", "06800", "06900", "11550", "06470"], phone="+525512345681",
         years_experience=6, has_insurance=True, completed_jobs=423, trust_score=4.5,
         lat=19.433, lng=-99.191, service_area_km=12.0, address_formatted="Col. Polanco, CDMX"),
    dict(id="PROV-012", name="José Luis Hernández", service="limpieza", rating=4.4, verified=True,
         zip_codes=["06000", "06600", "06700", "06470"], phone="+525512345689",
         years_experience=7, has_insurance=True, completed_jobs=298, trust_score=4.2,
         lat=19.432, lng=-99.133, service_area_km=8.0, address_formatted="Col. Centro, CDMX"),

    # --- IMPERMEABILIZACIÓN ---
    dict(id="PROV-005", name="Roberto Sánchez", service="impermeabilizacion", rating=4.3, verified=True,
         zip_codes=["06500", "06600", "06700", "03020"], phone="+525512345682",
         years_experience=10, has_insurance=True, completed_jobs=278, trust_score=4.2,
         lat=19.396, lng=-99.143, service_area_km=8.0, address_formatted="Col. Narvarte, CDMX"),
    dict(id="PROV-013", name="Lucía Rojas", service="impermeabilizacion", rating=4.7, verified=True,
         zip_codes=["06470", "06500", "06600", "06400"], phone="+525512345690",
         years_experience=11, has_insurance=True, completed_jobs=401, trust_score=4.6,
         lat=19.435, lng=-99.152, service_area_km=9.0, address_formatted="Col. San Rafael, CDMX"),

    # --- CARPINTERÍA ---
    dict(id="PROV-006", name="Laura Torres", service="carpinteria", rating=4.7, verified=True,
         zip_codes=["06600", "06700", "06800", "11800", "06140"], phone="+525512345683",
         years_experience=7, has_insurance=True, completed_jobs=312, trust_score=4.6,
         lat=19.407, lng=-99.188, service_area_km=7.0, address_formatted="Col. Escandón, CDMX"),
    dict(id="PROV-014", name="Ricardo Nava", service="carpinteria", rating=4.1, verified=True,
         zip_codes=["06400", "06500", "06700", "06600"], phone="+525512345691",
         years_experience=5, has_insurance=False, completed_jobs=156, trust_score=3.9,
         lat=19.446, lng=-99.157, service_area_km=6.0, address_formatted="Col. Santa María la Ribera, CDMX"),

    # --- JARDINERÍA ---
    dict(id="PROV-007", name="Pedro Hernández", service="jardineria", rating=4.1, verified=False,
         zip_codes=["06900", "04000", "04100"], phone="+525512345684",
         years_experience=3, has_insurance=False, completed_jobs=95, trust_score=3.2,
         lat=19.350, lng=-99.162, service_area_km=5.0, address_formatted="Col. Coyoacán Centro, CDMX"),
    dict(id="PROV-015", name="Elena Vázquez", service="jardineria", rating=4.5, verified=True,
         zip_codes=["06760", "06600", "06700", "06140"], phone="+525512345692",
         years_experience=8, has_insurance=True, completed_jobs=267, trust_score=4.4,
         lat=19.417, lng=-99.171, service_area_km=7.0, address_formatted="Col. Roma Sur, CDMX"),

    # --- ALBAÑILERÍA ---
    dict(id="PROV-008", name="Diana Flores", service="albañileria", rating=4.4, verified=True,
         zip_codes=["06600", "06500", "13000", "13200"], phone="+525512345685",
         years_experience=15, has_insurance=True, completed_jobs=689, trust_score=4.8,
         lat=19.295, lng=-99.056, service_area_km=15.0, address_formatted="San Pedro Tláhuac, CDMX"),
    dict(id="PROV-016", name="Armando Ruiz", service="albañileria", rating=4.2, verified=True,
         zip_codes=["09000", "06800", "06600", "03100"], phone="+525512345693",
         years_experience=10, has_insurance=True, completed_jobs=445, trust_score=4.3,
         lat=19.359, lng=-99.093, service_area_km=12.0, address_formatted="Col. Iztapalapa, CDMX"),

    # --- CERRAJERÍA ---
    dict(id="PROV-017", name="Fabián Mendoza", service="cerrajeria", rating=4.6, verified=True,
         zip_codes=["06000", "06600", "06700", "06500"], phone="+525512345694",
         years_experience=9, has_insurance=True, completed_jobs=378, trust_score=4.5,
         lat=19.432, lng=-99.133, service_area_km=6.0, address_formatted="Col. Centro, CDMX"),
    dict(id="PROV-018", name="Paola Jiménez", service="cerrajeria", rating=4.8, verified=True,
         zip_codes=["03100", "06600", "03020", "06800"], phone="+525512345695",
         years_experience=11, has_insurance=True, completed_jobs=523, trust_score=4.9,
         lat=19.386, lng=-99.169, service_area_km=7.0, address_formatted="Col. Del Valle Centro, CDMX"),
]


def seed_providers(engine):
    with Session(engine) as session:
        result = session.exec(text("SELECT COUNT(*) FROM providers")).first()
        if result and result[0] > 0:
            return
        for data in PROVIDERS_SEED_DATA:
            session.add(ProviderDB(**data))
        session.commit()
