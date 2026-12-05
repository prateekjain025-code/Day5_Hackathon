"""Illustrative clinical ontology for canonical entity resolution (synthetic subset;
RxNorm/ICD-10 codes are illustrative, not for clinical use)."""

# (node_id, type, canonical_name, aliases(brand/generic/codes))
ENTITIES = [
    ("DRUG:warfarin", "Drug", "Warfarin", ["coumadin", "jantoven", "rxnorm 11289", "rxnorm:11289"]),
    ("DRUG:fluconazole", "Drug", "Fluconazole", ["diflucan", "rxnorm 4450"]),
    ("DRUG:clarithromycin", "Drug", "Clarithromycin", ["biaxin", "rxnorm 21212"]),
    ("DRUG:simvastatin", "Drug", "Simvastatin", ["zocor", "rxnorm 36567"]),
    ("DRUG:metformin", "Drug", "Metformin", ["glucophage", "rxnorm 6809"]),
    ("DRUG:lisinopril", "Drug", "Lisinopril", ["zestril", "prinivil", "rxnorm 29046"]),
    ("DRUG:apixaban", "Drug", "Apixaban", ["eliquis", "rxnorm 1364430"]),
    ("DRUG:rivaroxaban", "Drug", "Rivaroxaban", ["xarelto", "rxnorm 1114195"]),
    ("DRUG:amiodarone", "Drug", "Amiodarone", ["cordarone", "pacerone", "rxnorm 703"]),
    ("DRUG:clopidogrel", "Drug", "Clopidogrel", ["plavix", "rxnorm 32968"]),
    ("DRUG:omeprazole", "Drug", "Omeprazole", ["prilosec", "rxnorm 7646"]),
    ("ENZ:CYP2C9", "Enzyme", "CYP2C9", ["cyp 2c9", "cytochrome p450 2c9"]),
    ("ENZ:CYP3A4", "Enzyme", "CYP3A4", ["cyp 3a4", "cytochrome p450 3a4"]),
    ("ENZ:CYP2C19", "Enzyme", "CYP2C19", ["cyp 2c19", "cytochrome p450 2c19"]),
    ("COND:ckd_stage_4", "Condition", "CKD stage 4", ["chronic kidney disease stage 4", "severe renal impairment", "n18.4", "icd-10 n18.4"]),
    ("COND:afib", "Condition", "Atrial fibrillation", ["afib", "af", "i48.91", "icd-10 i48.91"]),
    ("COND:t2dm", "Condition", "Type 2 diabetes", ["type 2 diabetes mellitus", "t2dm", "e11.9", "icd-10 e11.9"]),
    ("COND:htn", "Condition", "Hypertension", ["high blood pressure", "i10", "icd-10 i10"]),
    ("COND:hld", "Condition", "Hyperlipidemia", ["e78.5", "icd-10 e78.5"]),
    ("COND:acs", "Condition", "Acute coronary syndrome", ["acs", "i24.9", "icd-10 i24.9"]),
    ("POL:PA-ANTICOAG-01", "Policy", "PA-ANTICOAG-01", ["anticoagulant prior authorization policy", "pa-anticoag-01"]),
    ("POL:PA-ANTIPLT-03", "Policy", "PA-ANTIPLT-03", ["antiplatelet prior authorization policy", "pa-antiplt-03"]),
    ("POL:RD-07", "Policy", "RD-07", ["renal dosing policy rd-07", "renal dosing policy", "rd-07"]),
    ("POL:ST-03", "Policy", "ST-03", ["step therapy policy st-03", "step therapy policy", "st-03"]),
    ("POL:HIPAA-MN", "Policy", "HIPAA Minimum Necessary Standard", ["minimum necessary standard", "45 cfr 164.502(b)", "hipaa minimum necessary"]),
    ("POL:DISHA-CONSENT", "Policy", "DISHA Consent Requirement", ["disha consent", "disha consent requirement"]),
    ("POL:FORM-T1", "Policy", "Formulary Tier 1", ["tier 1 formulary", "formulary tier 1"]),
    ("POL:FORM-T3", "Policy", "Formulary Tier 3", ["tier 3 formulary", "formulary tier 3"]),
    ("CLASS:statin", "DrugClass", "Statin", ["hmg-coa reductase inhibitor", "statins"]),
    ("CLASS:doac", "DrugClass", "DOAC", ["direct oral anticoagulant", "direct oral anticoagulants", "doacs"]),
    ("CODE:CPT-93000", "Procedure", "CPT 93000", ["cpt 93000", "electrocardiogram", "ecg"]),
    ("CODE:CPT-99213", "Procedure", "CPT 99213", ["cpt 99213", "established patient office visit"]),
]

# relation -> base edge weight used for subgraph pruning (higher = more clinically salient)
RELATION_WEIGHTS = {
    "CONTRAINDICATED_IN": 1.0,
    "INTERACTS_WITH": 0.95,
    "INHIBITS": 0.9,
    "REQUIRES_DOSE_ADJUSTMENT_IN": 0.9,
    "REQUIRES_PRIOR_AUTH": 0.85,
    "STEP_THERAPY_BEFORE": 0.8,
    "METABOLIZED_BY": 0.8,
    "MANDATES": 0.8,
    "APPLIES_TO": 0.75,
    "GOVERNED_BY": 0.7,
    "INDICATED_FOR": 0.6,
    "COVERED_UNDER": 0.55,
    "MEMBER_OF": 0.4,
    "CODED_AS": 0.3,
    "RELATED_TO": 0.2,
}

# phrase (longest first at match time) -> relation
RELATION_PHRASES = {
    "requires prior authorization under": "REQUIRES_PRIOR_AUTH",
    "requires dose adjustment in": "REQUIRES_DOSE_ADJUSTMENT_IN",
    "requires step therapy with": "STEP_THERAPY_BEFORE",
    "is contraindicated in": "CONTRAINDICATED_IN",
    "is metabolized by": "METABOLIZED_BY",
    "is indicated for": "INDICATED_FOR",
    "is covered under": "COVERED_UNDER",
    "is governed by": "GOVERNED_BY",
    "is a member of": "MEMBER_OF",
    "is coded as": "CODED_AS",
    "interacts with": "INTERACTS_WITH",
    "applies to": "APPLIES_TO",
    "strongly inhibits": "INHIBITS",
    "inhibits": "INHIBITS",
    "mandates": "MANDATES",
}
SYMMETRIC = {"INTERACTS_WITH"}
